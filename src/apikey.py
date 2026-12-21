# src/apikey.py
"""The OpenAI key box, shared by the Query and Learn pages (bring your own key)."""
import streamlit as st

from nl2sparql import resolve_api_key

COST_PER_QUESTION = "$0.00025"


def current_key() -> str | None:
    """The key typed in this browser tab, or OPENAI_API_KEY from a local .env file."""
    return resolve_api_key(st.session_state.get("openai_key"))


def key_popover() -> None:
    with st.popover("API key", icon=":material/key:", width="stretch"):
        # Same widget key on every page, kept for the whole session but never saved anywhere.
        st.text_input("OpenAI API key", type="password", key="openai_key", placeholder="sk-...",
                      persist_state="session")
        if not st.session_state.get("openai_key") and resolve_api_key(None):
            st.caption("Using OPENAI_API_KEY from the local .env file.")
        st.caption("Used only to write queries from your questions. It stays in this browser tab and is never "
                   f"saved or logged. A question costs about {COST_PER_QUESTION} with gpt-4o-mini.")
