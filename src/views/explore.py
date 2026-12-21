# src/views/explore.py
"""Explore: focus on one thing and see what it's linked to, or see the whole company."""
from html import escape

import streamlit as st
from rdflib import URIRef
from rdflib.namespace import ORG

import state
import ui
from kg import EX, KIND_BY_KEY, entities, kind_of, label, local_name
from visualizer import COMPANY_KINDS, company, graph_html, neighbourhood

COMPANY = "company"
FOCUS_KINDS = ("employee", "project", "skill", "department", "office")
MAX_BUTTONS = 12

# How a link reads from each end. A stronger link (expert in, leads) hides the weaker one it implies.
OUTGOING = [(ORG.reportsTo, "Reports to"), (ORG.headOf, "Heads"), (ORG.memberOf, "Department"),
            (ORG.basedAt, "Office"), (EX.leads, "Leads"), (EX.worksOn, "Works on"),
            (EX.expertIn, "Expert in"), (EX.hasSkill, "Also knows"), (EX.ownedBy, "Owned by"),
            (EX.requiresSkill, "Needs"), (EX.inCategory, "Category")]
INCOMING = [(ORG.headOf, "Headed by"), (EX.leads, "Led by"), (EX.worksOn, "Team"),
            (ORG.reportsTo, "Direct reports"), (EX.expertIn, "Experts"), (EX.hasSkill, "Also have it"),
            (EX.ownedBy, "Projects"), (EX.requiresSkill, "Needed by"), (ORG.memberOf, "People"),
            (ORG.basedAt, "People"), (EX.inCategory, "Skills")]
WEAKER = {EX.hasSkill: EX.expertIn, EX.worksOn: EX.leads, ORG.memberOf: ORG.headOf}


def _focus_options(g) -> tuple[list[str], dict]:
    found = entities(g, kinds=FOCUS_KINDS)
    lookup = {local_name(iri): (iri, name, kind) for iri, name, kind in found}
    return [COMPANY] + list(lookup), lookup


def set_focus(value: str) -> None:
    st.session_state.focus = value


def _groups(g, node) -> list[tuple[str, list]]:
    groups = []
    for pred, title in OUTGOING:
        items = set(g.objects(node, pred))
        if pred in WEAKER:
            items -= set(g.objects(node, WEAKER[pred]))
        groups.append((title, items))
    for pred, title in INCOMING:
        items = set(g.subjects(pred, node))
        if pred in WEAKER:
            items -= set(g.subjects(WEAKER[pred], node))
        groups.append((title, items))
    out = []
    for title, items in groups:
        typed = sorted(((n, kind_of(g, n)) for n in items if kind_of(g, n)), key=lambda x: label(g, x[0]).lower())
        if typed:
            out.append((title, typed))
    return out


def _summary(g, node, kind) -> list[str]:
    v = lambda p: g.value(node, p)  # noqa: E731
    if kind.key == "employee":
        dept, office = v(ORG.memberOf), v(ORG.basedAt)
        hired = v(EX.hireDate)
        return [f"<strong>{escape(str(v(EX.jobTitle) or ''))}</strong>",
                f"{escape(label(g, dept)) if dept else 'No department'}, {escape(label(g, office)) if office else ''}"
                + (f". Joined {hired.toPython():%B %Y}." if hired is not None else "")]
    if kind.key == "project":
        status, start, end, budget = v(EX.status), v(EX.startDate), v(EX.endDate), v(EX.budget)
        timing = f"{status}" + (f", {start.toPython():%B %Y} to {end.toPython():%B %Y}" if end is not None
                                else f" since {start.toPython():%B %Y}" if start is not None else "")
        return [escape(str(v(EX.summary) or "")),
                f"<strong>{escape(timing)}</strong>. Budget ${int(budget):,}." if budget is not None else ""]
    if kind.key == "skill":
        holders, experts = len(set(g.subjects(EX.hasSkill, node))), len(set(g.subjects(EX.expertIn, node)))
        needed = len(set(g.subjects(EX.requiresSkill, node)))
        category = v(EX.inCategory)
        return [f"{escape(label(g, category)) if category else 'Uncategorised'} skill. "
                f"<strong>{holders} {'person has' if holders == 1 else 'people have'} it</strong>, "
                f"{experts} as experts. Needed by {needed} project{'s' if needed != 1 else ''}."]
    if kind.key == "department":
        people = len(set(g.subjects(ORG.memberOf, node)))
        return [f"<strong>{people} people</strong>, {len(set(g.subjects(EX.ownedBy, node)))} projects."]
    if kind.key == "office":
        people = len(set(g.subjects(ORG.basedAt, node)))
        return [f"{escape(str(v(EX.city)))}, {escape(str(v(EX.country)))}. <strong>{people} people</strong> work here."]
    return []


def _entity_panel(g, node, kind) -> None:
    st.html(ui.entity_header(kind, label(g, node), _summary(g, node, kind)))
    for i, (title, items) in enumerate(_groups(g, node)):
        with st.container(gap=None):
            st.html(f'<p class="kg-rel">{escape(title)}</p>')
            with st.container(horizontal=True, gap=None):
                for n, k in items[:MAX_BUTTONS]:
                    st.button(label(g, n), key=f"go-{k.key}-{i}-{local_name(n)}", type="tertiary",
                              on_click=set_focus, args=(local_name(n),))
            if len(items) > MAX_BUTTONS:
                st.html(f'<p class="kg-more">and {len(items) - MAX_BUTTONS} more, shown in the diagram</p>')


def _canvas(html: str, height: int) -> None:
    with st.container(key="canvas"):
        st.iframe(html, height=height)


def render() -> None:
    ss = st.session_state
    g = ss.graph
    ui.page_header("Explore", "Pick a person, project, skill, department or office to see everything it is "
                              "linked to, then follow the links. Or step back and see the whole company.")
    options, lookup = _focus_options(g)
    if "focus" in ss and ss.focus not in options:   # e.g. a person removed by an update
        ss.focus = COMPANY

    def describe(value: str) -> str:
        if value == COMPANY:
            return "The whole company"
        _, name, kind = lookup[value]
        return f"{name} ({kind.singular})"

    pick, reach, show = st.columns([2.2, 1, 2.8], vertical_alignment="bottom", gap="medium")
    focus = pick.selectbox("Focus on", options, key="focus", format_func=describe, bind="query-params",
                           persist_state="session")
    whole = focus == COMPANY
    hops = reach.segmented_control("Reach", [1, 2], key="hops", default=1, required=True,
                                   format_func=lambda h: "1 link" if h == 1 else "2 links",
                                   disabled=whole, persist_state="session")
    kinds = show.pills("Show", list(FOCUS_KINDS), key="show", selection_mode="multi", default=list(FOCUS_KINDS),
                       format_func=lambda k: KIND_BY_KEY[k].plural.capitalize(), disabled=whole,
                       persist_state="session")

    if whole:
        st.html(ui.legend(COMPANY_KINDS))
        html = state.remember(("company-view",), lambda: graph_html(
            g, *company(g), height=700, label_kinds={"project", "department", "office"}, label_size=24))
        _canvas(html, 700)
        st.caption("Skills are left out here to keep the picture readable, and people are unlabelled: hover a "
                   "dot to see who it is, or pick someone above.")
        return

    node: URIRef = lookup[focus][0]
    kind = lookup[focus][2]
    left, right = st.columns([0.36, 0.64], gap="large")
    with left:
        _entity_panel(g, node, kind)
    with right:
        shown = set(kinds or []) | {kind.key}
        key = ("ego", focus, hops, tuple(sorted(shown)))
        distance, edges = state.remember(key + ("data",), lambda: neighbourhood(g, node, hops or 1, shown))
        st.html(ui.legend({k.key for n in distance if (k := kind_of(g, n))}))
        _canvas(state.remember(key, lambda: graph_html(g, distance, edges, focus=node, height=620)), 620)
