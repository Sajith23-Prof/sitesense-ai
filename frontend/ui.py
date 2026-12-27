"""Look and feel: CSS + small reusable building blocks (cards, badges)."""
import html

import streamlit as st

CSS = """
<style>
/* page width and spacing */
.block-container {padding-top: 2rem; max-width: 1200px;}
h1, h2, h3 {letter-spacing: -0.02em;}

/* KPI cards */
.kpi {background:#FFFFFF; border:1px solid #E2E8F0; border-radius:14px; padding:18px 20px;
      box-shadow:0 1px 3px rgba(15,23,42,.06);}
.kpi .label {color:#64748B; font-size:.85rem; margin-bottom:6px;}
.kpi .value {font-size:1.7rem; font-weight:700; color:#0F172A;}
.kpi .hint {color:#94A3B8; font-size:.78rem; margin-top:4px;}

/* alert cards */
.alert-card {background:#FFFFFF; border:1px solid #E2E8F0; border-left:6px solid #94A3B8;
             border-radius:12px; padding:16px 18px; margin:4px 0 6px 0;
             box-shadow:0 1px 3px rgba(15,23,42,.06);}
.alert-card .title {font-weight:650; font-size:1.05rem; color:#0F172A; margin:6px 0;}
.alert-card .msg {color:#334155; font-size:.93rem; line-height:1.5;}
.alert-card .meta {color:#64748B; font-size:.82rem; margin-top:10px;}

/* badges */
.badge {display:inline-block; padding:2px 10px; border-radius:999px; font-size:.72rem;
        font-weight:600; margin-right:6px; letter-spacing:.02em;}
</style>
"""

TYPE_STYLE = {                     # colour + label for each alert type
    "REALLOCATION":   ("#16A34A", "#DCFCE7", "SAVING"),
    "IDLE_COST":      ("#D97706", "#FEF3C7", "IDLE COST"),
    "CLAIM_RISK":     ("#DC2626", "#FEE2E2", "CLAIM RISK"),
    "SUPPLIER_DELAY": ("#2563EB", "#DBEAFE", "SUPPLIER"),
}
SEVERITY_STYLE = {"HIGH": ("#B91C1C", "#FEE2E2"), "MEDIUM": ("#B45309", "#FEF3C7"),
                  "LOW": ("#475569", "#F1F5F9")}


def load_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def badge(text: str, color: str, background: str) -> str:
    return f'<span class="badge" style="color:{color};background:{background}">{html.escape(text)}</span>'


def kpi(label: str, value: str, hint: str = "") -> None:
    st.markdown(f'<div class="kpi"><div class="label">{html.escape(label)}</div>'
                f'<div class="value">{html.escape(value)}</div>'
                f'<div class="hint">{html.escape(hint)}</div></div>', unsafe_allow_html=True)


def aed(amount) -> str:
    return f"{amount:,.0f} AED" if amount else "0 AED"


def alert_card(alert: dict) -> None:
    color, bg, label = TYPE_STYLE.get(alert["type"], ("#475569", "#F1F5F9", alert["type"]))
    sev_color, sev_bg = SEVERITY_STYLE.get(alert["severity"], SEVERITY_STYLE["LOW"])
    meta = []
    if alert.get("estimated_impact_aed"):
        meta.append(f"💰 {aed(alert['estimated_impact_aed'])}")
    if alert.get("deadline"):
        meta.append(f"⏰ Notice deadline: {alert['deadline']}")
    if alert.get("equipment_code"):
        meta.append(f"🚜 {alert['equipment_code']}")
    if alert.get("project_code"):
        meta.append(f"🏗️ {alert['project_code']}")
    st.markdown(
        f'<div class="alert-card" style="border-left-color:{color}">'
        f'{badge(label, color, bg)}{badge(alert["severity"], sev_color, sev_bg)}'
        f'<div class="title">{html.escape(alert["title"])}</div>'
        f'<div class="msg">{html.escape(alert["message"])}</div>'
        f'<div class="meta">{" &nbsp;·&nbsp; ".join(html.escape(m) for m in meta)}</div></div>',
        unsafe_allow_html=True)