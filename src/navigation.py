# src/navigation.py
"""The app's pages, registered by app.py so any page can link to another."""
import streamlit as st

PAGES: dict = {}


def go(name: str) -> None:
    """Switch to a page by name. Does nothing when pages aren't registered (e.g. in tests)."""
    if name in PAGES:
        st.switch_page(PAGES[name])
