# SiteSense AI

A prototype of a construction resource app (Konstryx-style) with an AI layer, connected to SAP S/4HANA.

**Konstryx-style foundation:** projects and WBS, equipment fleet, resource requests with a 7-step flow
(request → availability → reserve → mobilise → operate → de-mobilise → close), daily site logs.

**AI features**
- **Predict**: finds idle machines and suggests moving them instead of renting, using net saving after transport cost
- **Protect**: classifies delays (client / supplier / internal) from site logs, warns about the claim notice deadline, drafts the notice letter
- **Speak**: a foreman's voice note in any language (Whisper + LLM) becomes a structured daily log, confirmed by a person
- **Smart Accept**: the manager approves a suggestion and the system acts, with an audit trail

**SAP S/4HANA:** reads purchase orders and suppliers through OData APIs (SAP sandbox) and prepares purchase requisitions
charged to the project's WBS element.

**Design rule:** Python calculates numbers and decides actions; the LLM classifies and writes; a person approves.

**Stack:** FastAPI, SQLModel (SQLite), Streamlit, LangChain + Groq, Groq Whisper, SAP S/4HANA OData APIs.

## Run locally
    python -m venv .venv && .venv\Scripts\activate
    pip install -r requirements.txt
    uvicorn backend.main:app --reload        # terminal 1
    streamlit run frontend/app.py            # terminal 2

Create a `.env` file with `GROQ_API_KEY`, `GROQ_MODEL` and (optional) `SAP_API_KEY`.

All companies, people and numbers in the demo data are fictional.