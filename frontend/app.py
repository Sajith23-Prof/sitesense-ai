"""SiteSense AI - frontend (Streamlit).

Run from the sitesense-ai folder (backend must be running too):
    streamlit run frontend/app.py
"""
import streamlit as st

from ui import load_css

st.set_page_config(page_title="SiteSense AI", page_icon="🏗️", layout="wide")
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
    st.caption("Demo by Mohamed Sajith · sample data is fictional")