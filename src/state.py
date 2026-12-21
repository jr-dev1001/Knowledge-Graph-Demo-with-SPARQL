# src/state.py
"""Per-visitor state: a private copy of the graph, and query results cached per graph version."""
import time

import streamlit as st

from examples import PEOPLE_QUERY
from kg import fresh_graph
from sparql_service import ParsedQuery, QueryResult, execute


def init() -> None:
    ss = st.session_state
    if "graph" not in ss:
        ss.graph = fresh_graph()
        ss.graph_version = 0
        ss.changed = False
        ss.memo = {}
    ss.setdefault("editor", PEOPLE_QUERY)
    ss.setdefault("pending", None)       # an update that removes data, waiting for confirmation
    ss.setdefault("last_update", None)   # {"query", "result" | "error"} of the last update run


def graph_changed() -> None:
    ss = st.session_state
    ss.graph_version += 1
    ss.changed = True
    ss.memo = {}


def reset_graph() -> None:
    ss = st.session_state
    ss.graph = fresh_graph()
    ss.graph_version += 1
    ss.changed = False
    ss.memo = {}
    ss.pending = None
    ss.last_update = None


def run_read(query: str | ParsedQuery) -> tuple[QueryResult, float]:
    """Run a read query, reusing the result until the graph changes. Returns (result, milliseconds)."""
    text = query.text if isinstance(query, ParsedQuery) else query
    key = ("query", text)
    memo = st.session_state.memo
    if key not in memo:
        started = time.perf_counter()
        result = execute(st.session_state.graph, query)
        memo[key] = (result, (time.perf_counter() - started) * 1000)
    return memo[key]


def remember(key, compute):
    """Cache any value derived from the graph until the graph changes."""
    memo = st.session_state.memo
    if key not in memo:
        memo[key] = compute()
    return memo[key]
