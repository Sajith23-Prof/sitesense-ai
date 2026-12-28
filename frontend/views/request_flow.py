"""Resource requests: create a request, then move it through the 7-step flow."""
from datetime import date, timedelta

import pandas as pd
import streamlit as st

import api

STEPS = ["REQUESTED", "AVAILABILITY_CHECKED", "RESERVED", "MOBILISED",
         "IN_OPERATION", "DEMOBILISED", "CLOSED"]
LABELS = {"REQUESTED": "Requested", "AVAILABILITY_CHECKED": "Availability checked",
          "RESERVED": "Reserved", "MOBILISED": "Mobilised to site",
          "IN_OPERATION": "In operation", "DEMOBILISED": "De-mobilised", "CLOSED": "Closed"}

st.title("Resource requests")
st.caption("Request → availability → reserve → mobilise → operate → de-mobilise → close")

try:
    projects = api.get("/projects")
    equipment = api.get("/equipment")
    requests_ = api.get("/requests")
except api.ApiError as e:
    st.error(str(e))
    st.stop()

new_col, list_col = st.columns([1, 2], gap="large")

# ---------------------------------------------------------------- new request
with new_col:
    with st.container(border=True):
        st.subheader("New request")
        project = st.selectbox("Project", projects, format_func=lambda p: f"{p['code']} · {p['name']}")
        wbs_list = api.get(f"/projects/{project['code']}/wbs")
        wbs = st.selectbox("Project part (WBS)", wbs_list,
                           format_func=lambda w: f"{w['code']} · {w['description']}")
        rtype = st.radio("Type", ["Equipment", "Material"], horizontal=True)
        if rtype == "Equipment":
            name = st.selectbox("Machine type", sorted({e["type"] for e in equipment}))
            quantity, unit = 1, "EA"
        else:
            name = st.text_input("Material", "Rebar 16mm")
            q, u = st.columns(2)
            quantity = q.number_input("Quantity", min_value=1.0, value=100.0)
            unit = u.selectbox("Unit", ["TO", "M3", "EA", "BAG"])
        d1, d2 = st.columns(2)
        start = d1.date_input("From", date.today() + timedelta(days=7))
        end = d2.date_input("To", date.today() + timedelta(days=60))
        who = st.text_input("Requested by", "Ahmed (Site Engineer)")

        if st.button("Submit request", type="primary", width="stretch"):
            try:
                result = api.post("/requests", json={
                    "project_code": project["code"], "wbs_code": wbs["code"],
                    "resource_type": rtype, "resource_name": name, "quantity": quantity,
                    "unit": unit, "start_date": start.isoformat(), "end_date": end.isoformat(),
                    "requested_by": who})
                st.session_state["selected_request"] = result["request"]["id"]
                st.toast(f"Request #{result['request']['id']} created", icon="✅")
                st.rerun()
            except api.ApiError as e:
                st.error(str(e))

# ---------------------------------------------------------------- list + detail
with list_col:
    st.subheader("All requests")
    if not requests_:
        st.info("No requests yet.")
        st.stop()

    table = pd.DataFrame(requests_)
    table["resource"] = table["quantity"].map("{:g}".format) + " " + table["unit"] + " " + table["resource_name"]
    table["status"] = table["status"].map(LABELS)
    st.dataframe(table[["id", "wbs_code", "resource", "start_date", "status", "equipment_code"]],
                 hide_index=True, width="stretch",
                 column_config={"id": "#", "wbs_code": "WBS", "resource": "Resource",
                                "start_date": "Start", "status": "Status", "equipment_code": "Machine"})

    ids = [r["id"] for r in requests_]
    default = ids.index(st.session_state["selected_request"]) if st.session_state.get("selected_request") in ids else 0
    request_id = st.selectbox("Open request", ids, index=default,
                              format_func=lambda i: f"#{i} · " + next(
                                  f"{r['resource_name']} for {r['wbs_code']}" for r in requests_ if r["id"] == i))
    detail = api.get(f"/requests/{request_id}")
    req, events = detail["request"], detail["events"]
    step = STEPS.index(req["status"])

    with st.container(border=True):
        st.markdown(f"**#{req['id']} · {req['quantity']:g} {req['unit']} {req['resource_name']}** "
                    f"for {req['wbs_code']} · {req['start_date']} → {req['end_date']}")
        st.progress((step + 1) / len(STEPS), text=f"Step {step + 1} of {len(STEPS)}: {LABELS[req['status']]}")

        # ----- the next action depends on the current step -----
        try:
            if req["status"] == "AVAILABILITY_CHECKED" and req["resource_type"] == "Equipment":
                options = api.get(f"/requests/{request_id}/availability")
                if options:
                    machine = st.selectbox("Choose a machine", options, format_func=lambda m: (
                        f"{m['code']} · {m['name']} · {m['location']} · free from {m['available_from']}"))
                    if st.button(f"Reserve {machine['code']}", type="primary"):
                        api.post(f"/requests/{request_id}/advance", json={"equipment_code": machine["code"]})
                        st.rerun()
                else:
                    st.warning("No machine of this type is free on the start date. "
                               "Options: external hire via SAP purchasing, or check the Dashboard "
                               "for an idle machine the AI suggests moving.")
            elif req["status"] == "AVAILABILITY_CHECKED":
                st.info("Materials are bought through SAP S/4HANA purchasing, charged to the WBS.")
                if st.button("Send to SAP S/4HANA (purchase requisition)", type="primary"):
                    st.session_state["s4_result"] = api.post(f"/requests/{request_id}/send-to-s4")["s4"]
                    st.rerun()
            elif req["status"] != "CLOSED":
                next_step = STEPS[step + 1]
                if st.button(f"Move to: {LABELS[next_step]}", type="primary"):
                    api.post(f"/requests/{request_id}/advance", json={})
                    st.rerun()
            else:
                st.success("This request is closed.")
        except api.ApiError as e:
            st.error(str(e))

        if req.get("s4_reference"):
            st.markdown(f"**SAP reference:** `{req['s4_reference']}`")
        s4_result = st.session_state.get("s4_result")
        if s4_result and s4_result["reference"] == req.get("s4_reference"):
            with st.expander("What was prepared for SAP S/4HANA", expanded=True):
                st.caption(f"{s4_result['method']} {s4_result['url']}")
                st.json(s4_result["payload"])
                st.caption(s4_result["note"])

        st.markdown("**Timeline**")
        for ev in events:
            st.markdown(f"✅ **{LABELS.get(ev['step'], ev['step'])}** · "
                        f"<span style='color:#64748B'>{ev['created_at'][:16].replace('T', ' ')} UTC</span>"
                        f"<br><span style='color:#334155'>{ev['detail']}</span>", unsafe_allow_html=True)