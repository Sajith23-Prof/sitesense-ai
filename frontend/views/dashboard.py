"""Dashboard: KPIs + AI alerts the project manager should act on."""
from datetime import date

import streamlit as st

import api
from ui import aed, alert_card, kpi

st.title("Project control dashboard")
st.caption("AI watches the daily site logs and tells you what needs attention.")

# ---------- action bar ----------
left, right = st.columns([3, 1])
with right:
    if st.button("🔍 Run AI scan", type="primary", width="stretch"):
        with st.spinner("AI is checking machines, delays and claims..."):
            try:
                predict = api.post("/ai/predict/run", timeout=120)
                protect = api.post("/ai/protect/run", timeout=120)
                st.toast(f"Scan done: {predict['alerts_created'] + protect['alerts_created']} alerts", icon="✅")
            except api.ApiError as e:
                st.error(str(e))

# ---------- load data ----------
try:
    alerts = api.get("/alerts")
except api.ApiError as e:
    st.error(str(e))
    st.stop()                                   # nothing else can work without the backend

savings = sum(a["estimated_impact_aed"] or 0 for a in alerts if a["type"] == "REALLOCATION")
at_risk = sum(a["estimated_impact_aed"] or 0 for a in alerts if a["type"] != "REALLOCATION")
deadlines = [date.fromisoformat(a["deadline"]) for a in alerts if a.get("deadline")]
days_left = min((d - date.today()).days for d in deadlines) if deadlines else None

# ---------- KPI row ----------
c1, c2, c3, c4 = st.columns(4)
with c1:
    kpi("Open alerts", str(len(alerts)), "found by AI")
with c2:
    kpi("Savings found", aed(savings), "by moving idle machines")
with c3:
    kpi("Money at risk", aed(at_risk), "idle cost + delays")
with c4:
    kpi("Next claim deadline", f"{days_left} days" if days_left is not None else "—",
        "send notice before this")

st.write("")

# ---------- result of the last Accept ----------
if st.session_state.get("last_action"):
    st.success("✅ Done: " + st.session_state.pop("last_action"))

# ---------- alerts ----------
st.subheader("What needs your attention")
if not alerts:
    st.info("No open alerts. Click **Run AI scan** to check the latest site logs.")

order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
for alert in sorted(alerts, key=lambda a: order.get(a["severity"], 3)):
    alert_card(alert)
    details, accept, dismiss = st.columns([6, 1, 1])
    with details:
        with st.expander("Evidence" + (" and draft notice" if alert.get("draft_notice") else "")):
            st.markdown(f"**Evidence:** {alert['evidence']}")
            if alert.get("draft_notice"):
                st.markdown("**Draft notice letter** (review before sending):")
                st.code(alert["draft_notice"], language=None, wrap_lines=True)
    if accept.button("✅ Accept", key=f"accept-{alert['id']}", width="stretch"):
        try:
            done = api.post(f"/alerts/{alert['id']}/accept")
            st.session_state["last_action"] = done["action_result"]
            st.rerun()
        except api.ApiError as e:
            st.error(str(e))
    if dismiss.button("✖ Dismiss", key=f"dismiss-{alert['id']}", width="stretch"):
        api.patch(f"/alerts/{alert['id']}", {"status": "DISMISSED"})
        st.rerun()


# ---------- decisions already taken (audit trail) ----------
try:
    accepted = api.get("/alerts", status="ACCEPTED")
except api.ApiError:
    accepted = []
if accepted:
    st.divider()
    st.subheader("Decisions taken")
    st.caption("Every accepted AI suggestion and what the system did. This is the audit trail.")
    for alert in accepted:
        with st.container(border=True):
            st.markdown(f"**{alert['title']}**")
            st.caption(f"✅ {alert['action_result']}")