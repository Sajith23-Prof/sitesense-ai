"""Run the FastAPI backend INSIDE the Streamlit app (for free one-place hosting).

Locally you run 2 servers (uvicorn + streamlit). On Streamlit Community Cloud we can run
only one app, so this starts the same FastAPI backend in a background thread on
127.0.0.1:8000. The frontend still talks to it through the same REST API.
Turned on with the secret/env variable RUN_BACKEND_IN_APP = "true".
"""
import os
import sys
import threading
import time
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]          # the sitesense-ai folder
PORT = 8000


@st.cache_resource(show_spinner="Starting the SiteSense AI backend...")
def start_backend() -> bool:
    """Start uvicorn once per server process, then wait until it is ready."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))               # so "import backend" works
    os.chdir(ROOT)                                  # so the database goes to sitesense-ai/data
    import uvicorn

    config = uvicorn.Config("backend.main:app", host="127.0.0.1", port=PORT, log_level="warning")
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(120):                            # wait up to 60 seconds
        if server.started:
            return True
        time.sleep(0.5)
    return False


def maybe_start_backend() -> None:
    if os.getenv("RUN_BACKEND_IN_APP", "").lower() == "true":
        if not start_backend():
            st.error("The backend did not start. Check the app logs.")
            st.stop()