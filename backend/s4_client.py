"""Connection to SAP S/4HANA Cloud through its OData APIs.

LIVE mode: calls SAP's free sandbox (real S/4HANA Cloud APIs with SAP's own sample data),
           using your API key from api.sap.com (header name: APIKey).
DEMO mode: if there is no key, or the call fails, it uses small sample data with the SAME
           field names, so the app keeps working. Every answer says which mode it used.

OData words used here (OData V2):
  $filter  -> which rows        e.g. Supplier eq '17300001'
  $select  -> which columns
  $top     -> how many rows
  $orderby -> sort order
  Answer shape: {"d": {"results": [ ...rows... ]}}
"""
import os
import re
from datetime import datetime, timezone

import requests
from dotenv import load_dotenv

load_dotenv()

SAP_API_KEY = os.getenv("SAP_API_KEY", "")
SAP_BASE_URL = os.getenv("SAP_BASE_URL", "https://sandbox.api.sap.com/s4hanacloud/sap/opu/odata/sap")

PO_SERVICE = "API_PURCHASEORDER_PROCESS_SRV"        # Purchase Order (OData V2)
BP_SERVICE = "API_BUSINESS_PARTNER"                 # Business Partner / Supplier (OData V2)
PR_SERVICE = "API_PURCHASEREQ_PROCESS_SRV"          # Purchase Requisition (OData V2)

# ---------- demo data (same field names as the real APIs) ----------
DEMO_SUPPLIERS = [
    {"Supplier": "17300001", "SupplierName": "Gulf Steel Trading LLC"},
    {"Supplier": "17300002", "SupplierName": "Emirates Ready Mix Concrete"},
    {"Supplier": "17300003", "SupplierName": "Desert Crane Rentals"},
    {"Supplier": "17300004", "SupplierName": "Al Safa Scaffolding Co."},
]
DEMO_POS = [
    {"PurchaseOrder": "4500000101", "Supplier": "17300001", "PurchaseOrderDate": "2026-11-03",
     "PurchaseOrderType": "NB", "CompanyCode": "1710", "DocumentCurrency": "AED"},
    {"PurchaseOrder": "4500000102", "Supplier": "17300002", "PurchaseOrderDate": "2026-11-10",
     "PurchaseOrderType": "NB", "CompanyCode": "1710", "DocumentCurrency": "AED"},
    {"PurchaseOrder": "4500000103", "Supplier": "17300003", "PurchaseOrderDate": "2026-11-18",
     "PurchaseOrderType": "NB", "CompanyCode": "1710", "DocumentCurrency": "AED"},
    {"PurchaseOrder": "4500000104", "Supplier": "17300001", "PurchaseOrderDate": "2026-12-01",
     "PurchaseOrderType": "NB", "CompanyCode": "1710", "DocumentCurrency": "AED"},
]
DEMO_PO_ITEMS = [
    {"PurchaseOrder": "4500000101", "PurchaseOrderItem": "10", "PurchaseOrderItemText": "Rebar 16mm B500B",
     "OrderQuantity": "120", "PurchaseOrderQuantityUnit": "TO", "NetPriceAmount": "2850.00"},
    {"PurchaseOrder": "4500000101", "PurchaseOrderItem": "20", "PurchaseOrderItemText": "Rebar 12mm B500B",
     "OrderQuantity": "80", "PurchaseOrderQuantityUnit": "TO", "NetPriceAmount": "2900.00"},
    {"PurchaseOrder": "4500000102", "PurchaseOrderItem": "10", "PurchaseOrderItemText": "Concrete C40 ready mix",
     "OrderQuantity": "900", "PurchaseOrderQuantityUnit": "M3", "NetPriceAmount": "310.00"},
    {"PurchaseOrder": "4500000103", "PurchaseOrderItem": "10", "PurchaseOrderItemText": "Mobile crane 50t hire",
     "OrderQuantity": "2", "PurchaseOrderQuantityUnit": "MON", "NetPriceAmount": "42000.00"},
    {"PurchaseOrder": "4500000104", "PurchaseOrderItem": "10", "PurchaseOrderItemText": "Rebar 20mm B500B",
     "OrderQuantity": "150", "PurchaseOrderQuantityUnit": "TO", "NetPriceAmount": "2875.00"},
]


def _odata_date(value):
    """OData V2 sends dates like '/Date(1492041600000)/'. Turn them into '2017-04-13'."""
    if isinstance(value, str):
        match = re.match(r"/Date\((\d+)", value)
        if match:
            return datetime.fromtimestamp(int(match.group(1)) / 1000, tz=timezone.utc).date().isoformat()
    return value


def _clean(row: dict) -> dict:
    """Remove OData technical fields (__metadata, links) and fix dates."""
    return {k: _odata_date(v) for k, v in row.items() if not k.startswith("__") and not isinstance(v, dict)}


def _quote(text: str) -> str:
    """Escape a value for use inside an OData $filter ('O'Brien' -> 'O''Brien')."""
    return text.replace("'", "''")


def status() -> dict:
    return {"mode": "LIVE" if SAP_API_KEY else "DEMO", "base_url": SAP_BASE_URL,
            "note": "Live SAP sandbox (read-only)" if SAP_API_KEY else "No SAP_API_KEY: using demo data"}


def _get(service: str, entity: str, params: dict, demo_rows: list[dict], demo_filter=None) -> dict:
    """Call one OData entity set. Falls back to demo data if there is no key or the call fails."""
    params = {k: v for k, v in params.items() if v not in (None, "")}
    url = f"{SAP_BASE_URL}/{service}/{entity}"
    if SAP_API_KEY:
        try:
            response = requests.get(url, params={**params, "$format": "json"}, timeout=20,
                                    headers={"APIKey": SAP_API_KEY, "Accept": "application/json"})
            response.raise_for_status()
            rows = response.json()["d"]["results"]
            return {"mode": "LIVE", "url": response.url, "rows": [_clean(r) for r in rows], "note": ""}
        except Exception as e:
            note = f"Live call failed ({type(e).__name__}). Showing demo data."
    else:
        note = "No SAP_API_KEY. Showing demo data."
    rows = [r for r in demo_rows if demo_filter is None or demo_filter(r)]
    return {"mode": "DEMO", "url": url, "rows": rows[: int(params.get("$top", 50))], "note": note}


# ---------- read functions ----------
def purchase_orders(supplier: str | None = None, top: int = 20) -> dict:
    return _get(PO_SERVICE, "A_PurchaseOrder",
                {"$top": top, "$orderby": "PurchaseOrderDate desc",
                 "$filter": f"Supplier eq '{_quote(supplier)}'" if supplier else None,
                 "$select": "PurchaseOrder,Supplier,PurchaseOrderDate,PurchaseOrderType,CompanyCode,DocumentCurrency"},
                DEMO_POS, (lambda r: r["Supplier"] == supplier) if supplier else None)


def purchase_order_items(purchase_order: str) -> dict:
    return _get(PO_SERVICE, "A_PurchaseOrderItem",
                {"$top": 50, "$filter": f"PurchaseOrder eq '{_quote(purchase_order)}'",
                 "$select": "PurchaseOrder,PurchaseOrderItem,PurchaseOrderItemText,OrderQuantity,"
                            "PurchaseOrderQuantityUnit,NetPriceAmount"},
                DEMO_PO_ITEMS, lambda r: r["PurchaseOrder"] == purchase_order)


def suppliers(search: str | None = None, top: int = 20) -> dict:
    needle = (search or "").lower()
    return _get(BP_SERVICE, "A_Supplier",
                {"$top": top, "$select": "Supplier,SupplierName",
                 "$filter": f"substringof('{_quote(search)}',SupplierName) eq true" if search else None},
                DEMO_SUPPLIERS, (lambda r: needle in r["SupplierName"].lower()) if search else None)


# ---------- write: purchase requisition ----------
def build_purchase_requisition(req) -> dict:
    """The JSON body S/4HANA expects to create a purchase requisition for a material request,
    with the cost assigned to the project's WBS element (account assignment category 'P')."""
    return {
        "PurchaseRequisitionType": "NB",
        "to_PurchaseReqnItem": {"results": [{
            "PurchaseRequisitionItem": "10",
            "PurchaseRequisitionItemText": f"{req.resource_name} for {req.wbs_code}"[:40],
            "RequestedQuantity": f"{req.quantity:g}",
            "BaseUnit": req.unit,
            "DeliveryDate": f"{req.start_date.isoformat()}T00:00:00",
            "Plant": "1710",
            "AccountAssignmentCategory": "P",               # P = project (WBS element)
            "to_PurchaseReqnAcctAssgmt": {"results": [{"WBSElement": req.wbs_code}]},
        }]},
    }


def create_purchase_requisition(req) -> dict:
    """The public sandbox is READ-ONLY, so we prepare the request but don't send it.
    In a real customer system this POST goes through an SAP BTP destination (OAuth + CSRF token)."""
    payload = build_purchase_requisition(req)
    return {
        "sent": False,
        "reference": f"PR-SIM-{req.id:05d}",
        "method": "POST",
        "url": f"{SAP_BASE_URL}/{PR_SERVICE}/A_PurchaseRequisitionHeader",
        "payload": payload,
        "note": "Simulated: the SAP sandbox is read-only. In production this is sent through a BTP destination.",
    }