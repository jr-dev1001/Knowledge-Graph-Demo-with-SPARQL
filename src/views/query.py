# src/views/query.py
"""Query: write SPARQL, start from an example, or have it written from a plain-English question."""
import time
from html import escape

import pandas as pd
import streamlit as st

import apikey
import state
import ui
from examples import EXAMPLES, PEOPLE_QUERY
from nl2sparql import MAX_QUESTION_CHARS, NLError, nl_to_sparql
from schema import describe_for_llm
from sparql_service import QueryError, QueryResult, execute, parse


# ---------------------------------------------------------------- callbacks
# Callbacks run before the page re-renders, which keeps the two-step confirmation reliable.

def load_example(query: str) -> None:
    st.session_state.editor = query
    st.session_state.pending = None


def run_update(query: str) -> None:
    ss = st.session_state
    try:
        started = time.perf_counter()
        result = execute(ss.graph, query)
        ss.last_update = {"query": query, "result": result, "ms": (time.perf_counter() - started) * 1000}
        state.graph_changed()
    except QueryError as err:
        ss.last_update = {"query": query, "error": str(err)}


def on_execute() -> None:
    ss = st.session_state
    query = ss.editor
    try:
        parsed = parse(query)
    except QueryError as err:
        ss.last_update = {"query": query, "error": str(err)}
        return
    if not parsed.is_update:
        return
    if parsed.destructive:
        ss.pending = query
    else:
        run_update(query)


def on_confirm() -> None:
    ss = st.session_state
    query, ss.pending = ss.pending, None
    if query:
        run_update(query)


def on_cancel() -> None:
    st.session_state.pending = None


def on_reset() -> None:
    state.reset_graph()
    st.session_state.flash = ("success", "Restored the original data.")


def on_write_query() -> None:
    ss = st.session_state
    try:
        sparql = nl_to_sparql(ss.get("nl_question", ""), apikey.current_key(),
                              schema=state.remember(("schema-text",), lambda: describe_for_llm(ss.graph)))
    except NLError as err:
        ss.flash = ("error", str(err))
        return
    ss.editor = sparql
    ss.pending = None
    try:
        parsed = parse(sparql)
    except QueryError as err:
        ss.flash = ("warning", f"The query that came back has a problem: {err} Fix it in the editor.")
        return
    if parsed.is_update:
        ss.flash = ("warning", "This query changes the data. Read it in the editor, then run it if it's right.")
    else:
        ss.flash = ("success", f"Wrote a {parsed.kind} query for you. The results are below.")


# ---------------------------------------------------------------- pieces

def _ask_bar() -> None:
    ss = st.session_state
    has_key = apikey.current_key() is not None
    question, write, key = st.columns([6, 1.5, 1.1], vertical_alignment="bottom", gap="small")
    question.text_input("Ask in plain English", key="nl_question", max_chars=MAX_QUESTION_CHARS,
                        placeholder="Who in Lisbon knows React?", persist_state="session")
    write.button("Write the query", on_click=on_write_query, disabled=not has_key, width="stretch",
                 icon=":material/auto_awesome:")
    with key:
        apikey.key_popover()
    if not has_key:
        st.caption("Writing queries from plain English needs an OpenAI API key. Add yours under API key. "
                   "Everything else works without one.")


def _examples_panel() -> None:
    with st.container(key="examples", height=440, border=False):
        for group, items in EXAMPLES.items():
            st.html(f'<p class="kg-examples-group">{escape(group)}</p>')
            for i, (title, query) in enumerate(items.items()):
                st.button(title, key=f"ex-{group}-{i}", type="tertiary", on_click=load_example, args=(query,),
                          width="stretch")


def show_result(result: QueryResult, ms: float | None, key: str) -> None:
    timing = f" in {ms:.0f} ms" if ms is not None else ""
    if result.kind == "ASK":
        st.html(f'<div class="kg-answer">{"Yes" if result.boolean else "No"}'
                f'<small>ASK answered{escape(timing)}</small></div>')
        return
    df = pd.DataFrame(result.rows, columns=result.columns)
    noun = "row" if result.kind == "SELECT" else "triple"
    st.html(f'<p class="kg-status"><strong>{len(df):,} {noun}{"" if len(df) == 1 else "s"}</strong>{escape(timing)}</p>')
    if df.empty:
        st.info("No results. Try loosening a filter or check the spelling of names.")
        return
    st.dataframe(df, hide_index=True, width="stretch", height="auto" if len(df) <= 12 else 460)
    if result.kind == "SELECT":
        st.download_button("Download CSV", df.to_csv(index=False), "results.csv", "text/csv",
                           key=f"csv-{key}", icon=":material/download:", on_click="ignore")
    else:
        st.download_button("Download Turtle", result.graph.serialize(format="turtle"), "results.ttl",
                           "text/turtle", key=f"ttl-{key}", icon=":material/download:", on_click="ignore")


def render() -> None:
    ss = st.session_state
    ui.page_header("Query", "Write SPARQL, start from an example, or ask in plain English and get the query "
                            "written for you. Questions run as you type; changes to the data wait for you.")
    _ask_bar()
    if flash := ss.pop("flash", None):
        getattr(st, flash[0])(flash[1])

    editor_col, examples_col = st.columns([0.68, 0.32], gap="large")
    with examples_col:
        st.html('<p class="kg-question">Examples</p>')
        _examples_panel()
    with editor_col:
        st.text_area("SPARQL", key="editor", height=330, persist_state="session",
                     help="Prefixes ex:, foaf:, org:, rdf:, rdfs:, xsd: and owl: are declared for you. "
                          "Press Ctrl+Enter to run.")
        query = ss.editor
        if ss.pending and ss.pending != query:
            ss.pending = None                    # the query changed: that confirmation no longer applies
        try:
            parsed = parse(query)
        except QueryError as err:
            parsed = None
            st.error(str(err))

        will_change = bool(parsed and parsed.is_update and not ss.pending)
        with st.container(horizontal=True, vertical_alignment="center"):
            if will_change:
                st.button("Run update", type="primary", on_click=on_execute, icon=":material/play_arrow:")
            st.space("stretch")
            st.button("Restore original data", on_click=on_reset, disabled=not ss.changed,
                      icon=":material/restart_alt:", type="tertiary")
        if will_change:
            note = " You'll be asked to confirm, because it removes data." if parsed.destructive else ""
            st.caption(f"This changes the data ({', '.join(parsed.operations)}).{note}")

        if parsed and parsed.is_update and ss.pending:
            st.warning(f"**This removes data from the graph** ({', '.join(parsed.operations)}). Run it?")
            with st.container(horizontal=True):
                st.button("Yes, run it", type="primary", on_click=on_confirm)
                st.button("Cancel", on_click=on_cancel)

    if parsed and not parsed.is_update:
        try:
            result, ms = state.run_read(parsed)
            show_result(result, ms, "query")
        except QueryError as err:
            st.error(str(err))

    last = ss.last_update
    if last and last["query"] == ss.editor:
        if "error" in last:
            st.error(last["error"])
        else:
            r = last["result"]
            st.success(f"Changed the data: {r.added} fact{'s' if r.added != 1 else ''} added, "
                       f"{r.removed} removed. Restore the original data at any time.")
            st.html('<p class="kg-question">Everyone now</p>')
            result, ms = state.run_read(PEOPLE_QUERY)
            show_result(result, None, "people")
