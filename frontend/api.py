"""Small helper to call our FastAPI backend from Streamlit.

Every page uses these functions, so the backend address lives in ONE place.
"""
import os

import requests

API_URL = os.getenv("API_URL", "http://127.0.0.1:8000")


class ApiError(Exception):
    """Raised when the backend answers with an error, or can't be reached."""


def _call(method: str, path: str, timeout: int = 30, **kwargs):
    try:
        response = requests.request(method, f"{API_URL}{path}", timeout=timeout, **kwargs)
    except requests.ConnectionError:
        raise ApiError("Cannot reach the backend. Is uvicorn running on port 8000?")
    except requests.Timeout:
        raise ApiError("The backend took too long to answer. Please try again.")
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail", response.text)
        except ValueError:
            detail = response.text
        raise ApiError(f"{response.status_code}: {detail}")
    return response.json()


def get(path: str, **params):
    return _call("GET", path, params=params)


def post(path: str, json=None, timeout: int = 30, **kwargs):
    return _call("POST", path, json=json, timeout=timeout, **kwargs)


def patch(path: str, json=None):
    return _call("PATCH", path, json=json)