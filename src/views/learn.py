# src/views/learn.py
"""Learn: how the ontology is designed, how the RDF graph is built, how SPARQL asks it questions,
and how a language model writes SPARQL grounded in the graph. Every example is live."""
import os
from html import escape

import pandas as pd
import streamlit as st
from rdflib import RDF, URIRef
from rdflib.namespace import ORG

import apikey
import charts
import navigation
import state
import teach
import ui
from kg import EX, KIND_BY_KEY, PREFIXES, entities, kind_of, label, local_name, ontology_graph, qname
from nl2sparql import (DEFAULT_MODEL, MAX_OUTPUT_TOKENS, MAX_QUESTION_CHARS, NLError, ask_model,
                       build_messages, extract_sparql)
from schema import describe_for_llm
from sparql_service import QueryError, parse
from views.query import show_result
from visualizer import graph_html, neighbourhood

CHAPTERS = {
    "ontology": "1. Design the ontology",
    "rdf": "2. Build the graph with RDF",
    "sparql": "3. Ask with SPARQL",
    "llm": "4. Let an LLM write SPARQL",
}
OWN_QUESTION = "Ask your own question"
ACCENT = "#9db2ff"



# ---------------------------------------------------------------- small pieces

def code(text: str) -> str:
    return f"<code>{escape(text)}</code>"


def chapter_header(key: str, purpose: str, files: list[str]) -> None:
    n = list(CHAPTERS).index(key) + 1
    title = CHAPTERS[key].split(". ", 1)[1]
    file_list = " ".join(code(f) for f in files)
    st.html(f'<header class="kg-chapter"><span class="kg-step">Step {n} of {len(CHAPTERS)}</span>'
            f"<h2>{escape(title)}</h2><p>{purpose}</p>"
            f'<div class="kg-files">In this project: {file_list}</div></header>')


def lesson(key: str, title: str, *paragraphs: str, ratio=(0.42, 0.58)):
    """A lesson: explanation on the left, the live example on the right. Returns the right column."""
    box = st.container(key=f"lesson-{key}")
    text_col, art_col = box.columns(list(ratio), gap="large")
    with text_col:
        st.html(f'<div class="kg-lesson"><h3>{escape(title)}</h3>'
                + "".join(f"<p>{p}</p>" for p in paragraphs) + "</div>")
    return art_col


def checklist(items: list[tuple[str, str, str]]) -> str:
    """items: (status ok|bad|warn, main text html, detail html)."""
    rows = "".join(f'<li class="{s}"><span>{main}'
                   + (f"<small>{detail}</small>" if detail else "") + "</span></li>" for s, main, detail in items)
    return f'<ul class="kg-checks">{rows}</ul>'


def chain(g, nodes: list, predicate: str) -> str:
    parts = []
    for i, n in enumerate(nodes):
        if i:
            parts.append(f'<span class="kg-edge"><i>{escape(predicate)}</i><b></b></span>')
        parts.append(ui.node(kind_of(g, n), label(g, n)))
    return f'<div class="kg-chain">{"".join(parts)}</div>'


def term_checks(g, query: str) -> list[tuple[str, str, str]]:
    """One line for the terms the graph knows, one line per term it doesn't."""
    terms = teach.terms_used(query)
    known = [t for t in terms if teach.term_status(g, t) != "unknown"]
    items = []
    if known:
        items.append(("ok", f"{len(known)} term{'s' if len(known) != 1 else ''} the graph knows",
                      " ".join(code(t) for t in known)))
    for term in terms:
        if term not in known:
            items.append(("bad", f"{code(term)} doesn't exist in this graph",
                          "It isn't in the ontology or the data, so it was guessed."))
    return items


def example_person(g):
    """Karla Hamilton if he is still in this session's graph, otherwise someone else with a manager."""
    if g.value(EX.employee_karla_hamilton, ORG.reportsTo) is not None:
        return EX.employee_karla_hamilton
    return min((s for s in g.subjects(ORG.reportsTo, None) if kind_of(g, s)), key=str, default=None)


def next_buttons(key: str) -> None:
    keys = list(CHAPTERS)
    i = keys.index(key)
    with st.container(horizontal=True, key="chapter-nav"):
        if i > 0:
            st.button(f"Back: {CHAPTERS[keys[i - 1]].split('. ', 1)[1]}", on_click=set_chapter,
                      args=(keys[i - 1],), icon=":material/arrow_back:")
        st.space("stretch")
        if i < len(keys) - 1:
            st.button(f"Next: {CHAPTERS[keys[i + 1]].split('. ', 1)[1]}", type="primary", on_click=set_chapter,
                      args=(keys[i + 1],), icon=":material/arrow_forward:", icon_position="right")


def set_chapter(key: str) -> None:
    st.session_state.chapter = key


# ---------------------------------------------------------------- 1. ontology

COMPETENCY = [
    ("Which projects are missing a skill they need?", ["ex:Project", "ex:requiresSkill", "ex:worksOn", "ex:hasSkill"]),
    ("Who in Lisbon knows React?", ["ex:Employee", "org:basedAt", "ex:city", "ex:hasSkill"]),
    ("How many people roll up to each leader?", ["org:reportsTo", "org:headOf", "ex:Department"]),
    ("Which skills does only a handful of people have?", ["ex:Skill", "ex:hasSkill"]),
]
REUSE = [
    ("A person and their name", "foaf:Person, foaf:name", "FOAF"),
    ("A department", "org:OrganizationalUnit", "W3C Organization"),
    ("Belongs to a department", "org:memberOf", "W3C Organization"),
    ("Has a manager", "org:reportsTo", "W3C Organization"),
    ("Heads a department", "org:headOf", "W3C Organization"),
    ("An office, and working from it", "org:Site, org:basedAt", "W3C Organization"),
    ("A skill, and having it", "ex:Skill, ex:hasSkill", "New, in ex:"),
    ("A project, and working on it", "ex:Project, ex:worksOn", "New, in ex:"),
]


def on_check_record() -> None:
    ss = st.session_state
    text = ss.get("learn_record", "")
    ss.learn_check = (text, teach.check_record(ss.graph, text))


def on_valid_record() -> None:
    st.session_state.learn_record = teach.VALID_RECORD
    st.session_state.learn_check = None


def on_broken_record() -> None:
    st.session_state.learn_record = teach.BROKEN_RECORD
    st.session_state.learn_check = None


def chapter_ontology(g) -> None:
    chapter_header("ontology",
                   "An ontology is the vocabulary of a knowledge graph: the <strong>kinds of thing</strong> that "
                   "exist (classes) and the <strong>ways they can be linked</strong> (properties). It comes "
                   "first, because every fact and every query is written with its terms.",
                   ["data/ontology.ttl", "data/shapes.ttl"])

    art = lesson("o-questions", "Start from the questions",
                 "Write down the questions the graph must answer, then list the terms each one needs. "
                 "These are called <strong>competency questions</strong>. They keep the ontology small and "
                 "make sure nothing important is missing.",
                 "The four questions on the Overview page shaped this ontology.")
    rows = "".join(f"<tr><td>{escape(q)}</td><td>{' '.join(code(t) for t in terms)}</td></tr>"
                   for q, terms in COMPETENCY)
    art.html(f'<table class="kg-props kg-table"><thead><tr><th>Question</th><th>Terms it needs</th></tr></thead>'
             f"<tbody>{rows}</tbody></table>")

    art = lesson("o-reuse", "Reuse standard vocabularies",
                 "Before inventing a term, check whether a standard one exists. Other people and tools already "
                 "understand it, and data from different sources can be combined.",
                 f"This project reuses {code('foaf:')} for people and the W3C Organization ontology "
                 f"({code('org:')}) for departments, managers and offices. Only skills and projects needed new "
                 f"terms, which live in the project's own namespace, {code('ex:')}.")
    rows = "".join(f"<tr><td>{escape(c)}</td><td>{' '.join(code(t.strip()) for t in terms.split(','))}</td>"
                   f"<td>{escape(src)}</td></tr>" for c, terms, src in REUSE)
    art.html(f'<table class="kg-props kg-table"><thead><tr><th>Concept</th><th>Term</th><th>From</th></tr></thead>'
             f"<tbody>{rows}</tbody></table>")

    art = lesson("o-classes", "Define the classes",
                 f"Each class is declared with {code('a owl:Class')} (<em>a</em> is short for "
                 f"{code('rdf:type')}).",
                 f"{code('rdfs:subClassOf foaf:Person')} says every employee is also a person, so any tool that "
                 "knows FOAF understands Acme's people.",
                 f"{code('rdfs:label')} and {code('rdfs:comment')} are written for humans. In step 4 they are "
                 "also given to the language model, so a clear comment leads to better queries.")
    art.code(teach.ontology_block("ex:Employee", "ex:Department"), language="turtle", wrap_lines=True)

    art = lesson("o-properties", "Define the properties",
                 f"An <strong>object property</strong> links two things: {code('ex:hasSkill')} points from an "
                 f"employee to a skill. A <strong>datatype property</strong> holds a value: {code('ex:hireDate')} "
                 "holds a date.",
                 f"{code('rdfs:domain')} says which class has the property and {code('rdfs:range')} what it "
                 f"points to. {code('rdfs:subPropertyOf')} makes a more specific link: being an expert in a "
                 "skill implies having it.")
    art.code(teach.ontology_block("ex:hasSkill", "ex:expertIn", "ex:hireDate"), language="turtle", wrap_lines=True)

    terms = teach.ontology_terms()
    onto = ontology_graph()
    n_classes = sum(1 for t in terms if " a owl:Class" in teach.source_blocks(teach.ONTOLOGY_FILE)[t])
    art = lesson("o-lookup", "Look up any term",
                 f"The ontology describes {n_classes} classes and {len(terms) - n_classes} properties. Pick one "
                 "to see its definition, exactly as written in the file, and how much of the data uses it.")
    with art:
        term = st.selectbox("Term", terms, key="learn_term", persist_state="session")
        st.code(teach.ontology_block(term), language="turtle", wrap_lines=True)
        prefix, name = term.split(":", 1)
        iri = URIRef(PREFIXES[prefix] + name)
        if (iri, RDF.type, None) in onto and " a owl:Class" in teach.source_blocks(teach.ONTOLOGY_FILE)[term]:
            st.caption(f"{len(set(g.subjects(RDF.type, iri))):,} things in the graph have this type.")
        else:
            st.caption(f"{len(list(g.triples((None, iri, None)))):,} triples in the graph use this property.")

    art = lesson("o-shapes", "Add rules with SHACL",
                 "The ontology says what terms mean. It doesn't say what a record must contain. That is the "
                 "job of <strong>SHACL shapes</strong>: rules such as <em>every employee has exactly one "
                 "department</em> or <em>level is one of eight values</em>.",
                 "The tests check all of the data against these shapes. The app also reads them to build the "
                 "Schema page and to describe the graph to the language model in step 4, so the shapes are the "
                 "single source of truth for what the data looks like.")
    art.code(teach.shape_excerpt(), language="turtle", wrap_lines=True)

    art = lesson("o-try", "Try it: check a record",
                 "This new employee has several mistakes. Check the record against the shapes, fix what they "
                 "report, and check again. The record is only checked; nothing is added to the graph.",
                 f"Terms the ontology doesn't define, such as a made-up property, are flagged too. The same "
                 "check catches terms a language model invents.")
    ss = st.session_state
    ss.setdefault("learn_record", teach.BROKEN_RECORD)
    with art:
        st.text_area("New employee (Turtle)", key="learn_record", height=230, persist_state="session")
        with st.container(horizontal=True):
            st.button("Check against the shapes", type="primary", on_click=on_check_record,
                      icon=":material/rule:")
            st.button("Show a valid version", type="tertiary", on_click=on_valid_record)
            st.button("Start again", type="tertiary", on_click=on_broken_record)
        checked = ss.get("learn_check")
        if checked and checked[0] == ss.learn_record:
            result = checked[1]
            if result.error:
                st.html(checklist([("bad", escape(result.error), "")]))
            elif result.valid:
                st.html(checklist([("ok", f"No problems. These {result.triples} triples fit the shapes.",
                                    "They could be added to the graph with INSERT DATA on the Query page.")]))
            else:
                items = [("bad", escape(i.message), f"{code(i.subject)} {code(i.prop)}") for i in result.issues]
                items += [("warn", f"{code(t)} isn't defined in the ontology",
                           "Nothing would stop you storing it, but no query or tool would know what it means.")
                          for t in result.unknown]
                items += [("warn", f"No shape applies to {code(s)}",
                           f"It has no type. Add {code('a ex:Employee')} (or another class) so it can be checked.")
                          for s in result.untyped]
                st.html(checklist(items))
        elif checked:
            st.caption("The record changed. Check it again.")

    next_buttons("ontology")


# ---------------------------------------------------------------- 2. RDF

def chapter_rdf(g) -> None:
    chapter_header("rdf",
                   "A knowledge graph is a set of facts. In RDF every fact is a <strong>triple</strong>: a "
                   "subject, a predicate and an object. Put the triples together and they form a network of "
                   "linked things.",
                   ["scripts/generate_data.py", "data/company.ttl"])

    employee = example_person(g)
    if employee is None:
        st.info("This chapter's examples need people in the graph. Restore the original data on the Query page.")
        return next_buttons("rdf")
    manager, name = g.value(employee, ORG.reportsTo), label(g, employee)
    art = lesson("r-triple", "One fact is one triple",
                 "The subject and the predicate are always <strong>IRIs</strong>: web-style names that mean the "
                 "same thing everywhere. The object is either another IRI, which links to another thing, or a "
                 "<strong>literal</strong>, a value such as a name or a date.",
                 f"Prefixes keep IRIs short: {code('org:reportsTo')} stands for "
                 f"{code('http://www.w3.org/ns/org#reportsTo')}.")
    with art:
        if manager is not None:
            st.html(chain(g, [employee, manager], "reports to"))
            rows = "".join(f"<tr><td>{part}</td><td>{code(qname(g, t))}</td><td><small>{escape(str(t))}</small>"
                           f"</td></tr>" for part, t in (("Subject", employee), ("Predicate", ORG.reportsTo),
                                                         ("Object", manager)))
            st.html(f'<table class="kg-props kg-table"><thead><tr><th>Part</th><th>Short name</th>'
                    f"<th>Full IRI</th></tr></thead><tbody>{rows}</tbody></table>")
            st.code(f"{qname(g, employee)} org:reportsTo {qname(g, manager)} .", language="turtle", wrap_lines=True)

    hired = g.value(employee, EX.hireDate)
    art = lesson("r-literals", "Values are literals with a type",
                 f"A literal can carry a datatype. Typed as {code('xsd:date')}, a hire date can be compared and "
                 "sorted. As plain text it would only be a string of characters.")
    with art:
        st.code(f'{qname(g, employee)} foaf:name "{label(g, employee)}" .\n'
                f'{qname(g, employee)} ex:hireDate "{hired}"^^xsd:date .', language="turtle", wrap_lines=True)
        later, _ = state.run_read(f'SELECT (COUNT(?p) AS ?n) WHERE {{ ?p ex:hireDate ?d '
                                  f'FILTER(?d > "{hired}"^^xsd:date) }}')
        st.caption(f"Because the date is typed, a query can ask who joined after {name}: "
                   f"{later.rows[0]['n']} people.")

    text, count = teach.subject_turtle(g, employee)
    art = lesson("r-turtle", "Turtle writes many triples at once",
                 f"Turtle is the text format this project stores RDF in. A {code(';')} continues with the same "
                 f"subject, a {code(',')} repeats the same subject and predicate, and a {code('.')} ends the "
                 f"statement. {code('a')} is short for {code('rdf:type')}.",
                 f"These {count} triples are everything the graph says about {escape(name)}.")
    art.code(text, language="turtle", wrap_lines=True)

    art = lesson("r-generate", "Generate the triples with code",
                 "Nobody types 2,000 triples by hand. <code>scripts/generate_data.py</code> builds the company "
                 "from lists of departments, skills and projects, picks names with a fixed random seed, and "
                 "adds every fact with <strong>rdflib</strong>, the Python RDF library.",
                 "Because the seed is fixed, the script writes the same file every time, and the tests check "
                 "that it does. This is the loop that writes each person:")
    with art:
        st.code(teach.generator_excerpt(), language="python")
        st.code("python scripts/generate_data.py          # writes data/company.ttl\n"
                "python scripts/generate_data.py --check  # fails if the file is out of date", language="bash")

    art = lesson("r-explore", "See one thing as triples",
                 "Pick anything in the graph to see what is stated about it, three ways.",
                 "Links that point <em>at</em> it, such as the people who work on a project, are stored with "
                 "those people. They show in the diagram and the triple list, but not in its own Turtle.")
    with art:
        found = entities(g, kinds=("employee", "project", "skill", "department", "office"))
        lookup = {local_name(iri): (iri, name, kind) for iri, name, kind in found}
        start = list(lookup).index("project_atlas") if "project_atlas" in lookup else 0
        pick = st.selectbox("Thing", list(lookup), key="learn_thing", index=start,
                            format_func=lambda k: f"{lookup[k][1]} ({lookup[k][2].singular})",
                            persist_state="session")
        node = lookup[pick][0]
        turtle_tab, triples_tab, diagram_tab = st.tabs(["Turtle", "Triples", "Diagram"], key="learn_thing_tabs")
        with turtle_tab:
            st.code(teach.subject_turtle(g, node)[0], language="turtle", wrap_lines=True)
        with triples_tab:
            rows = [{"subject": qname(g, s), "predicate": qname(g, p), "object": qname(g, o) if isinstance(o, URIRef)
                     else str(o)} for s, p, o in sorted(g.triples((node, None, None)))]
            rows += [{"subject": qname(g, s), "predicate": qname(g, p), "object": qname(g, o)}
                     for s, p, o in sorted(g.triples((None, None, node)))]
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch",
                         height="auto" if len(rows) <= 12 else 420)
        with diagram_tab:
            kinds = {"employee", "project", "skill", "department", "office"}
            html = state.remember(("learn-diagram", pick), lambda: graph_html(
                g, *neighbourhood(g, node, 1, kinds), focus=node, height=440))
            with st.container(key="canvas-learn"):
                st.iframe(html, height=440)

    art = lesson("r-load", "Load it and use it",
                 "The app reads the file once with rdflib. Each visitor then gets their own copy, so changes "
                 "made on the Query page stay private and can be undone.",
                 "The chart shows how the graph is made: which predicates the facts use most.")
    with art:
        st.code('from rdflib import Graph\n\ng = Graph()\ng.parse("data/company.ttl")\n'
                f"print(len(g))   # {len(g):,} triples", language="python")
        result, _ = state.run_read("SELECT ?predicate (COUNT(*) AS ?triples) WHERE { ?s ?predicate ?o } "
                                   "GROUP BY ?predicate ORDER BY DESC(?triples) LIMIT 10")
        df = pd.DataFrame(result.rows, columns=result.columns)
        charts.chart_with_table(df, charts.ranked_bars(df, "predicate", "triples", ACCENT, "Triples"),
                                "learn-predicates")

    next_buttons("rdf")


# ---------------------------------------------------------------- 3. SPARQL

QUERY_FORMS = [
    ("SELECT", "A table of rows", "Who in Lisbon knows React?"),
    ("ASK", "Yes or no", "Does anyone in Austin know Rust?"),
    ("CONSTRUCT", "New triples, a new graph", "Who collaborates with whom"),
    ("DESCRIBE", "Everything about one thing", "Everything about the Atlas project"),
    ("INSERT, DELETE", "Changes to the data (asks first)", "Hire someone, move someone"),
]


def chapter_sparql(g) -> None:
    chapter_header("sparql",
                   "SPARQL is the query language for RDF. A query describes the facts you are looking for as "
                   "<strong>triple patterns</strong> with blanks to fill in, and the engine finds every way to "
                   "fill them.",
                   ["src/sparql_service.py"])

    patterns = teach.FUNNELS["Who in Lisbon knows React?"]
    art = lesson("s-pattern", "A query is a pattern",
                 f"Words starting with {code('?')} are <strong>variables</strong>. Each line of the WHERE block "
                 "is a triple pattern. A result is one way of filling in the variables so that every pattern "
                 "matches a fact in the graph.",
                 f"{code('SELECT')} picks which variables to return.")
    with art:
        query = teach.funnel_query(patterns)
        st.code(query, language="sparql", wrap_lines=True)
        result, ms = state.run_read(query)
        show_result(result, ms, "learn-pattern")

    art = lesson("s-funnel", "Watch a query narrow down",
                 "Each pattern you add keeps only the people who also match it. The engine is free to choose "
                 "the order; the result is the same.")
    with art:
        which = st.segmented_control("Query", list(teach.FUNNELS), key="learn_funnel", default=list(teach.FUNNELS)[0],
                                     required=True, persist_state="session")
        steps = teach.funnel(g, teach.FUNNELS[which])
        top = max(steps[0][1], 1)
        rows = "".join(f'<code>{escape(p)}</code><div class="kg-bar"><span style="width:{100 * n / top:.1f}%">'
                       f"</span></div><b>{n}</b>" for p, n in steps)
        st.html(f'<div class="kg-funnel"><span>Pattern added</span><span>People who match</span><span></span>'
                f"{rows}</div>")

    person = example_person(g)
    path = [person] if person is not None else []
    while path and (boss := g.value(path[-1], ORG.reportsTo)) is not None and boss not in path:
        path.append(boss)
    art = lesson("s-paths", "Follow links with property paths",
                 f"A {code('/')} joins two steps: {code('org:basedAt/ex:city')} goes from a person to their "
                 "office and on to its city.",
                 f"A {code('+')} repeats a step one or more times: {code('org:reportsTo+')} climbs the whole "
                 "reporting line, however long it is.")
    with art:
        who = qname(g, person) if person is not None else "ex:employee_karla_hamilton"
        q = f"SELECT ?manager WHERE {{\n  {who} org:reportsTo+ ?m .\n  ?m foaf:name ?manager .\n}}"
        st.code(q, language="sparql")
        if len(path) > 1:
            st.html(chain(g, path, "reports to"))
            st.caption(f"The query returns the {len(path) - 1} people above {label(g, person)} in this chain.")

    art = lesson("s-forms", "Different questions, different forms",
                 "SELECT is the most common form, but SPARQL has one for each kind of answer. Updates change "
                 "the data; in this app anything that removes data waits for you to confirm.")
    with art:
        rows = "".join(f"<tr><td>{code(f)}</td><td>{escape(a)}</td><td>{escape(e)}</td></tr>"
                       for f, a, e in QUERY_FORMS)
        st.html(f'<table class="kg-props kg-table"><thead><tr><th>Form</th><th>Answer</th><th>Example on the Query '
                f"page</th></tr></thead><tbody>{rows}</tbody></table>")
        if st.button("Try them on the Query page", icon=":material/code:"):
            navigation.go("query")

    next_buttons("sparql")


# ---------------------------------------------------------------- 4. LLM -> SPARQL

def model_name() -> str:
    return os.getenv("OPENAI_MODEL", DEFAULT_MODEL)


def on_send(question: str) -> None:
    ss = st.session_state
    replies = ss.setdefault("learn_replies", {})
    try:
        reply = ask_model(question, apikey.current_key(),
                          schema=state.remember(("schema-text",), lambda: describe_for_llm(ss.graph)))
        replies[question] = {"reply": reply, "model": model_name()}
    except NLError as err:
        replies[question] = {"error": str(err)}


def step(i: int, title: str, text: str):
    box = st.container(key=f"llmstep-{i}")
    box.html(f'<div class="kg-stephead"><span class="kg-stepnum">{i}</span><h4>{escape(title)}</h4></div>'
             f'<p class="kg-steptext">{text}</p>')
    return box


def grounding_demo(g) -> None:
    art = lesson("l-why", "Why the model needs the graph",
                 "A language model knows SPARQL in general but nothing about this graph. Asked “Who in Lisbon "
                 f"knows React?” with no help, it has to guess the terms. Guesses like {code('ex:location')} "
                 "look reasonable but don't exist, so the query runs and finds nothing.",
                 "The fix is <strong>grounding</strong>: put a description of the graph into the prompt. Here "
                 "it is generated from the ontology, the shapes and the data, so it stays right when they change.",
                 ratio=(0.34, 0.66))
    with art:
        left, right = st.columns(2, gap="medium")
        for col, title, query, note in (
                (left, "Without the graph's schema", extract_sparql(teach.UNGROUNDED.reply),
                 "Illustration: a query a model could plausibly write without the schema. It runs on the live graph."),
                (right, "With the graph's schema", teach.GROUNDED_QUERY,
                 "The query this project's prompt shows the model as an example.")):
            with col.container(border=True, height="stretch"):
                st.html(f'<p class="kg-question">{title}</p>')
                st.code(query, language="sparql", wrap_lines=True)
                result, _ = state.run_read(query)
                n = len(result.rows)
                st.html(checklist([("ok" if n else "bad",
                                    f"{n} {'person' if n == 1 else 'people'} found", "")] + term_checks(g, query)))
                st.caption(note)
        st.caption("foaf:Person is mentioned in the ontology, but people in the data are typed ex:Employee and "
                   "this app doesn't infer types, so that pattern matches nothing either.")


def removed_parts(reply: str, query: str) -> list[str]:
    notes = []
    if "```" in reply:
        notes.append("the code fence (```)")
    n_prefix = sum(1 for ln in reply.splitlines() if ln.strip().upper().startswith(("PREFIX", "BASE")))
    if n_prefix:
        notes.append(f"{n_prefix} PREFIX line{'s' if n_prefix > 1 else ''}, because the app declares the prefixes")
    body = reply.replace("```sparql", "").replace("```", "")
    first, last = query.strip().splitlines()[0].strip(), query.strip().splitlines()[-1].strip()
    if body.strip() and not body.strip().startswith(first) and "PREFIX" not in body.split(first)[0].upper():
        notes.append("the sentence before the query")
    if body.strip() and not body.strip().endswith(last):
        notes.append("the sentence after the query")
    return notes


def reply_steps(g, reply: str) -> None:
    """Steps 4 to 6: extract, check and run the query in a reply."""
    ss = st.session_state
    query = extract_sparql(reply)
    with step(4, "Pull out the query", "The app keeps only the query, so stray text can't break it."):
        notes = removed_parts(reply, query) if query else []
        st.code(query or "(no query found)", language="sparql")
        st.caption(("Removed " + ", ".join(notes) + ".") if notes else "Nothing needed removing.")

    try:
        parsed = parse(query)
        error = None
    except QueryError as err:
        parsed, error = None, str(err)

    with step(5, "Check it before running", "The query is parsed and checked before it touches the graph."):
        items = []
        if parsed:
            items.append(("ok", f"Valid SPARQL: a {parsed.kind} query", ""))
            items.append(("ok", "Uses only allowed operations",
                          "LOAD, SERVICE, FROM, DROP and similar are rejected."))
            items += term_checks(g, query)
            if parsed.is_update:
                items.append(("warn", f"Changes the data ({', '.join(parsed.operations)})",
                              "So it doesn't run by itself. Open it in the editor, read it, and run it there."))
            else:
                items.append(("ok", "Only reads the data", "So it is safe to run straight away."))
        else:
            items.append(("bad", escape(error), "Open it in the editor to fix it."))
        st.html(checklist(items))

    with step(6, "Run it on the graph", "A read-only query runs on your copy of the graph, and the answer "
              "comes back as rows, a yes or no, or new triples."):
        if parsed and not parsed.is_update:
            result, ms = state.run_read(parsed)
            show_result(result, ms, "learn-llm")
        elif parsed:
            st.caption("Not run: this query changes the data.")
        if st.button("Open in the editor", icon=":material/code:", key="learn-open"):
            ss.editor = query
            ss.pending = None
            navigation.go("query")


def chapter_llm(g) -> None:
    ss = st.session_state
    chapter_header("llm",
                   "A language model can turn a plain-English question into SPARQL, as long as it knows the "
                   "graph's vocabulary. This step follows one question through the whole pipeline: from the "
                   "knowledge graph, to the prompt, to the model's reply, to a checked query and its results.",
                   ["src/schema.py", "src/nl2sparql.py", "src/sparql_service.py"])
    grounding_demo(g)

    with st.container(key="lesson-l-pipeline"):
        st.html('<div class="kg-lesson"><h3>Follow one question through the pipeline</h3>'
                "<p>Pick an example question, or ask your own. Steps 1 and 2 are computed now from the live graph; "
                "step 3 calls the model only when you press the button.</p></div>")
        options = [s.question for s in teach.SAMPLES] + [OWN_QUESTION]
        picked = st.pills("Question", options, key="learn_question_pick", default=options[0], required=True,
                          label_visibility="collapsed", persist_state="session")
        sample = next((s for s in teach.SAMPLES if s.question == picked), None)
        if sample is None:
            question = st.text_input("Your question", key="learn_own_question", max_chars=MAX_QUESTION_CHARS,
                                     placeholder="Which projects does Carmen Harris lead?", persist_state="session")
        else:
            question = sample.question
        question = (question or "").strip()

        schema = state.remember(("schema-text",), lambda: describe_for_llm(g))
        messages = build_messages(question or "(your question)", schema)
        input_tokens = sum(teach.estimate_tokens(m["content"]) for m in messages) + teach.CHAT_OVERHEAD

        with step(1, "Describe the graph", "The app writes a plain-text description of the graph. Nothing here is "
                  "typed by hand: each line is read from the project's files."):
            left, right = st.columns([0.4, 0.6], gap="large")
            left.html(checklist([
                ("ok", "Classes and their properties", f"From the SHACL shapes: {code('sh:targetClass')}, "
                 f"{code('sh:path')}, what each points to, and how many ({code('sh:minCount')}, "
                 f"{code('sh:maxCount')})."),
                ("ok", "What each one means", f"The {code('rdfs:comment')} from the ontology."),
                ("ok", "The names that exist", "Read from the data, so the model spells Lisbon office and "
                 "Financial Modeling exactly as the graph does."),
            ]))
            left.caption(f"About {teach.estimate_tokens(schema):,} tokens.")
            right.code(schema, language=None, height=320, wrap_lines=True)

        with step(2, "Build the prompt", "The description goes into the <strong>system message</strong> with the "
                  "instructions: the prefixes that exist, how IRIs are named, which operations are forbidden, two "
                  "worked examples, and “reply with the query only”. The question is the <strong>user "
                  "message</strong>."):
            left, right = st.columns([0.4, 0.6], gap="large")
            cost = teach.estimate_cost(input_tokens)
            left.html(checklist([
                ("ok", f"About {input_tokens:,} input tokens", f"Plus a reply of up to {MAX_OUTPUT_TOKENS} tokens."),
                ("ok", f"About ${cost:.5f} with {DEFAULT_MODEL}",
                 "At $0.15 per million input tokens and $0.60 per million output tokens."),
                ("ok", "Temperature 0", "The same question gets the same answer as far as possible."),
            ]))
            with right:
                with st.expander(f"System message ({len(messages[0]['content']):,} characters)"):
                    st.code(messages[0]["content"], language=None, height=360, wrap_lines=True)
                st.code(messages[1]["content"], language=None)
                st.caption("User message")

        reply_info = ss.get("learn_replies", {}).get(question) if question else None
        live = reply_info is not None and "reply" in reply_info
        with step(3, "The model replies", "The two messages go to the model, which answers with text. The "
                  "instructions ask for the query only, but replies often include more."):
            has_key = apikey.current_key() is not None
            with st.container(horizontal=True, vertical_alignment="center"):
                st.button(f"Send to {model_name()}", type="primary", on_click=on_send, args=(question,),
                          disabled=not (has_key and question), icon=":material/send:")
                with st.container(width=160):
                    apikey.key_popover()
                st.caption(f"Costs about ${teach.estimate_cost(input_tokens):.5f} on your key."
                           if has_key else "Add an OpenAI API key to send the question to the model.")
            if reply_info and "error" in reply_info:
                st.error(reply_info["error"])
            if live:
                reply = reply_info["reply"]
                st.caption(f"Reply from {reply_info['model']}")
                st.code(reply or "(empty reply)", language=None, wrap_lines=True)
            elif sample is not None:
                reply = sample.reply
                st.code(reply, language=None, wrap_lines=True)
                st.caption("Example reply, written for this page to show what replies usually look like. "
                           "It is not a recorded model call. Send the question to get the model's own reply.")
            else:
                reply = None
                st.info("Type a question and send it to see the model's reply and the steps that follow.")

        if reply is not None:
            reply_steps(g, reply)

    art = lesson("l-safety", "What keeps it reliable",
                 "Language models are good at SPARQL syntax but can't know a private graph. Everything on this "
                 "list closes a gap between the two.")
    art.html(checklist([
        ("ok", "The schema comes from the shapes", "Change the shapes and the prompt changes with them."),
        ("ok", "Real names are in the prompt", "The model doesn't have to guess how a skill or office is spelled."),
        ("ok", "Prefixes are declared by the app", "PREFIX lines from the model are removed."),
        ("ok", "Every query is parsed first", "A syntax error shows its line and column instead of failing later."),
        ("ok", "Unknown terms are easy to spot", "Step 5 lists any term that isn't in the ontology or the data."),
        ("ok", "Risky operations are blocked", "No reading files or URLs, no wiping the graph."),
        ("ok", "Updates never run by themselves", "You read the query and run it yourself."),
        ("ok", "Costs are capped", f"{MAX_QUESTION_CHARS} characters in, {MAX_OUTPUT_TOKENS} tokens out."),
        ("ok", "Your key stays in your browser tab", "It is never saved or logged."),
    ]))

    next_buttons("llm")


# ---------------------------------------------------------------- page

def render() -> None:
    ss = st.session_state
    g = ss.graph
    ui.page_header("Learn", "How this project turns a company into a knowledge graph, and how a language model "
                            "writes SPARQL for it. Four steps, each using the project's real files. Every example "
                            "runs on the live graph.")
    chapter = st.segmented_control("Chapter", list(CHAPTERS), key="chapter", default="ontology", required=True,
                                   format_func=CHAPTERS.get, label_visibility="collapsed", width="stretch",
                                   bind="query-params", persist_state="session")
    {"ontology": chapter_ontology, "rdf": chapter_rdf, "sparql": chapter_sparql,
     "llm": chapter_llm}[chapter or "ontology"](g)
