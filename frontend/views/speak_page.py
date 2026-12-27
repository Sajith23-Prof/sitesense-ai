"""Speak: a foreman's voice note (any language) becomes a daily site log."""
import pandas as pd
import streamlit as st

import api

SAMPLES = {
    "Hindi": ("TWR-01", "आज क्रेन ने 5 घंटे काम किया और 5 घंटे क्लाइंट की स्लैब डिज़ाइन की मंज़ूरी का "
                        "इंतज़ार किया। 20 स्टील फिक्सर साइट पर थे।"),
    "Arabic": ("VIL-02", "الرافعة عملت ٨ ساعات اليوم وتوقفت ساعتين بسبب الرياح القوية. ٣٠ عامل في الموقع."),
    "Malayalam": ("TWR-01", "ഇന്ന് എക്സ്കവേറ്റർ 7 മണിക്കൂർ പണിയെടുത്തു, 3 മണിക്കൂർ ഡീസൽ തീർന്നതിനാൽ നിന്നു."),
}
COLUMNS = ["equipment_code", "hours_worked", "hours_idle", "idle_reason", "workers_count", "notes"]

st.title("Speak: voice note to daily log")
st.caption("The foreman talks in his own language. AI fills the daily log. A person checks it before saving.")

try:
    projects = api.get("/projects")
    machine_codes = [m["code"] for m in api.get("/equipment")]
except api.ApiError as e:
    st.error(str(e))
    st.stop()

codes = [p["code"] for p in projects]
project = st.selectbox("Project", codes, index=codes.index(st.session_state.get("speak_project", codes[0])),
                       format_func=lambda c: next(f"{p['code']} · {p['name']}" for p in projects if p["code"] == c))


def clean_rows(table: pd.DataFrame) -> list[dict]:
    """Turn the edited table into clean JSON rows (empty cells become 0, "" or None)."""
    rows = []
    for row in table.to_dict("records"):
        empty = lambda v: v is None or (isinstance(v, float) and pd.isna(v)) or v == ""
        if all(empty(v) for v in row.values()):
            continue                                        # skip blank rows added by mistake
        rows.append({
            "equipment_code": None if empty(row["equipment_code"]) else row["equipment_code"],
            "hours_worked": 0 if empty(row["hours_worked"]) else float(row["hours_worked"]),
            "hours_idle": 0 if empty(row["hours_idle"]) else float(row["hours_idle"]),
            "idle_reason": "" if empty(row["idle_reason"]) else str(row["idle_reason"]),
            "workers_count": 0 if empty(row["workers_count"]) else int(row["workers_count"]),
            "notes": "" if empty(row["notes"]) else str(row["notes"]),
        })
    return rows


def make_draft(call):
    """Run one backend call and keep the draft in memory (session_state)."""
    with st.spinner("AI is listening and filling the log..."):
        try:
            st.session_state["draft"] = call()
        except api.ApiError as e:
            st.error(str(e))


# ---------------------------------------------------------------- step 1: input
record_tab, upload_tab, text_tab = st.tabs(["🎙️ Record", "⬆️ Upload audio", "⌨️ Type text"])

with record_tab:
    audio = st.audio_input("Record a voice note (any language)")
    if audio and st.button("Create draft from recording", type="primary"):
        make_draft(lambda: api.post("/ai/speak/voice", timeout=120, data={"project_code": project},
                                    files={"file": ("note.wav", audio.getvalue(), "audio/wav")}))

with upload_tab:
    upload = st.file_uploader("Voice note file", type=["m4a", "mp3", "wav", "ogg", "webm", "mp4"])
    if upload and st.button("Create draft from file", type="primary"):
        make_draft(lambda: api.post("/ai/speak/voice", timeout=120, data={"project_code": project},
                                    files={"file": (upload.name, upload.getvalue(), upload.type)}))

with text_tab:
    st.caption("No microphone? Type the note, or try a sample:")
    cols = st.columns(len(SAMPLES))
    for col, (language, (sample_project, sample_text)) in zip(cols, SAMPLES.items()):
        if col.button(f"{language} sample", width="stretch"):
            st.session_state["speak_text"] = sample_text
            st.session_state["speak_project"] = sample_project
            st.rerun()
    text = st.text_area("Site note", key="speak_text", height=110)
    if st.button("Create draft from text", type="primary", disabled=not text.strip()):
        make_draft(lambda: api.post("/ai/speak/text", timeout=120,
                                    json={"project_code": project, "text": text}))

# ---------------------------------------------------------------- step 2: review draft
draft = st.session_state.get("draft")
if draft:
    st.divider()
    st.subheader("Check the draft before saving")
    info, words = st.columns([1, 2])
    with info:
        st.markdown(f"**Language:** {draft['language']}  \n**Source:** {draft['source']}  \n"
                    f"**Project:** {draft['project_code']}")
        log_date = st.date_input("Log date", pd.to_datetime(draft["log_date"]).date())
    with words:
        st.markdown("**Original words**")
        st.info(draft["original_text"])
        if draft.get("english_translation"):
            st.markdown("**English translation**")
            st.success(draft["english_translation"])

    for warning in draft["warnings"]:
        st.warning(warning)

    st.markdown("**Daily log lines** (click a cell to correct it)")
    table = pd.DataFrame(draft["entries"], columns=COLUMNS)
    edited = st.data_editor(
        table, num_rows="dynamic", hide_index=True, width="stretch",
        column_config={
            "equipment_code": st.column_config.SelectboxColumn("Machine", options=machine_codes),
            "hours_worked": st.column_config.NumberColumn("Worked (h)", min_value=0, max_value=24, step=0.5),
            "hours_idle": st.column_config.NumberColumn("Idle (h)", min_value=0, max_value=24, step=0.5),
            "idle_reason": st.column_config.TextColumn("Idle reason (English)", width="large"),
            "workers_count": st.column_config.NumberColumn("Workers", min_value=0, step=1),
            "notes": st.column_config.TextColumn("Notes"),
        })

    save, cancel, _ = st.columns([1, 1, 3])
    if save.button("✅ Confirm and save", type="primary", width="stretch"):
        confirmed = {**draft, "log_date": log_date.isoformat(), "entries": clean_rows(edited)}
        try:
            saved = api.post("/ai/speak/confirm", json=confirmed)
            del st.session_state["draft"]
            st.session_state["speak_saved"] = len(saved)
            st.rerun()
        except api.ApiError as e:
            st.error(str(e))
    if cancel.button("✖ Discard", width="stretch"):
        del st.session_state["draft"]
        st.rerun()

if st.session_state.get("speak_saved"):
    st.success(f"Saved {st.session_state.pop('speak_saved')} log line(s). "
               "Go to the Dashboard and click **Run AI scan** to see what the AI finds.")