"""SiteSense AI - frontend (Streamlit).

Run from the sitesense-ai folder (backend must be running too):
    streamlit run frontend/app.py
"""
import streamlit as st

from local_backend import maybe_start_backend
from ui import load_css

st.set_page_config(page_title="SiteSense AI", page_icon="🏗️", layout="wide")
maybe_start_backend()               # online (Streamlit Cloud): run the backend inside this app
load_css()

with st.sidebar:
    st.markdown("## 🏗️ SiteSense AI")
    st.caption("Construction resources + AI, connected to SAP S/4HANA")

pages = [
    st.Page("views/dashboard.py", title="Dashboard", icon="🏠", default=True),
    st.Page("views/request_flow.py", title="Resource requests", icon="📋"),
    st.Page("views/speak_page.py", title="Speak (voice log)", icon="🎙️"),
    st.Page("views/sap_page.py", title="SAP S/4HANA", icon="🔗"),
]
st.navigation(pages).run()

with st.sidebar:
    st.divider()
    if st.button("↺ Reset demo data", width="stretch",
                 help="Reload the sample projects, machines and logs with fresh dates"):
        import api
        try:
            api.post("/demo/reset", timeout=60)
            st.session_state.clear()
            st.toast("Demo data reloaded", icon="✅")
            st.rerun()
        except api.ApiError as e:
            st.error(str(e))
    st.caption("Demo by Mohamed Sajith · sample data is fictional")