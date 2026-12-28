"""SAP S/4HANA: browse purchase orders and suppliers through S/4HANA's OData APIs."""
import pandas as pd
import streamlit as st

import api

st.title("SAP S/4HANA connection")
st.caption("S/4HANA is the system of record for purchasing and money. SiteSense reads it through OData APIs.")

try:
    status = api.get("/s4/status")
except api.ApiError as e:
    st.error(str(e))
    st.stop()

if status["mode"] == "LIVE":
    st.success(f"🔗 Connected to the SAP S/4HANA Cloud sandbox (read-only) · {status['base_url']}")
else:
    st.info("💾 Demo mode: add SAP_API_KEY to .env to read live data from SAP's sandbox.")


def show_source(result: dict) -> None:
    """Show which mode answered, and the exact OData call (great for the interview)."""
    if result["note"] and status["mode"] == "LIVE":     # key is set, but this call fell back
        st.warning(result["note"])
    st.caption(f"Source: **{result['mode']}** · OData call: `{result['url']}`")


po_tab, supplier_tab = st.tabs(["🧾 Purchase orders", "🏢 Suppliers"])

with po_tab:
    supplier_filter = st.text_input("Filter by supplier number (optional)", placeholder="e.g. 17300001")
    try:
        result = api.get("/s4/purchase-orders", supplier=supplier_filter or None, top=20)
    except api.ApiError as e:
        st.error(str(e))
        st.stop()
    show_source(result)
    if not result["rows"]:
        st.info("No purchase orders found.")
    else:
        st.dataframe(pd.DataFrame(result["rows"]), hide_index=True, width="stretch")
        po = st.selectbox("Show items of purchase order", [r["PurchaseOrder"] for r in result["rows"]])
        items = api.get(f"/s4/purchase-orders/{po}/items")
        show_source(items)
        st.dataframe(pd.DataFrame(items["rows"]), hide_index=True, width="stretch")

with supplier_tab:
    search = st.text_input("Search supplier name", placeholder="e.g. steel")
    result = api.get("/s4/suppliers", search=search or None)
    show_source(result)
    st.dataframe(pd.DataFrame(result["rows"]), hide_index=True, width="stretch")