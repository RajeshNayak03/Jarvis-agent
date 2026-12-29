"""Talks to the backend, and shows its text safely."""

import re

import httpx
import streamlit as st

API = "http://127.0.0.1:8000"


def request(method: str, path: str, **options) -> tuple[object, str]:
    """Ask the backend. Returns the reply and "", or None and the problem."""
    try:
        response = httpx.request(method, API + path, timeout=30, **options)
    except httpx.HTTPError:
        return None, "The backend is not running. Start it with: python -m researchai.api"
    if response.is_success:
        return response.json(), ""
    detail = response.json().get("detail") if "json" in response.headers.get("content-type", "") else ""
    return None, detail if isinstance(detail, str) and detail else "The backend did not accept this."


def call(method: str, path: str, **options):
    """Like request, but shows the problem on the page and returns None."""
    reply, problem = request(method, path, **options)
    if problem:
        st.error(problem, icon=":material/error:")
    return reply


def show(text: str) -> None:
    # An image address could send private text to a website, so images are never loaded.
    st.markdown(text.replace("![", "!\\["))


def plain(text: str) -> str:
    """A name or title for a button or heading, without Markdown."""
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|:$~<>])", r"\\\1", text)
