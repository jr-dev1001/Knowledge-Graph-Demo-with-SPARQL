"""The Learn page and its helpers. No test calls the OpenAI API: the model is replaced by a fake."""
import ast

import pytest
from rdflib import Graph
from streamlit.testing.v1 import AppTest

import teach
from conftest import SRC
from kg import EX, fresh_graph
from nl2sparql import extract_sparql
from sparql_service import execute, parse

# ------------------------------------------------------------------ helpers (teach.py)


def test_excerpts_come_from_the_real_files():
    assert teach.ontology_block("ex:Employee").startswith("ex:Employee a owl:Class ;")
    assert "rdfs:subClassOf foaf:Person" in teach.ontology_block("ex:Employee")
    terms = teach.ontology_terms()
    assert terms[:6] == ["ex:Employee", "ex:Department", "ex:Office", "ex:Project", "ex:Skill", "ex:SkillCategory"]
    assert "ex:expertIn" in terms and "org:reportsTo" in terms
    ast.parse(teach.generator_excerpt())                                  # a complete Python block
    shapes = Graph().parse(data=teach.PREFIX_HEADER + "@prefix sh: <http://www.w3.org/ns/shacl#> .\n"
                           + teach.shape_excerpt(), format="turtle")    # the excerpt is valid Turtle
    assert len(shapes) > 10


def test_subject_turtle_round_trips():
    g = fresh_graph()
    text, n = teach.subject_turtle(g, EX.employee_karla_hamilton)
    parsed = Graph().parse(data=teach.PREFIX_HEADER + text, format="turtle")
    assert n == len(parsed) == len(list(g.triples((EX.employee_karla_hamilton, None, None))))


def test_terms_used_ignores_strings_and_iris():
    query = 'SELECT ?n WHERE { ?p ex:hasSkill ?s . ?s rdfs:label "ex:notATerm" . ?p <http://x/ex:no> ?o }'
    assert teach.terms_used(query) == ["ex:hasSkill", "rdfs:label"]


@pytest.mark.parametrize("term, status", [
    ("ex:hasSkill", "ontology"), ("foaf:Person", "ontology"), ("ex:project_atlas", "data"),
    ("rdfs:label", "standard"), ("ex:location", "unknown"),
])
def test_term_status(term, status):
    assert teach.term_status(fresh_graph(), term) == status


def test_broken_record_gets_plain_explanations():
    check = teach.check_record(fresh_graph(), teach.BROKEN_RECORD)
    messages = " | ".join(i.message for i in check.issues)
    assert "Hire date must be a date" in messages
    assert '"Intern" isn\'t allowed' in messages
    assert "Based at has 2 values" in messages
    assert "Member of is missing" in messages
    assert check.unknown == ["ex:favouriteColour"] and not check.valid


def test_valid_record_passes_and_problems_are_reported():
    g = fresh_graph()
    assert teach.check_record(g, teach.VALID_RECORD).valid
    assert teach.check_record(g, 'ex:x foaf:name "X" .').untyped == ["ex:x"]
    assert "line 2" in teach.check_record(g, 'ex:x a ex:Employee ;\n  foaf:name "X" ').error
    assert teach.check_record(g, "").error == "Write at least one triple."
    assert len(g) == len(fresh_graph())                                 # checking never changes the graph


def test_funnels_only_ever_narrow():
    g = fresh_graph()
    for patterns in teach.FUNNELS.values():
        counts = [n for _, n in teach.funnel(g, patterns)]
        assert counts == sorted(counts, reverse=True) and counts[-1] > 0


def test_example_replies_extract_to_queries_that_work():
    g = fresh_graph()
    for sample in teach.SAMPLES:
        parsed = parse(extract_sparql(sample.reply))
        assert all(teach.term_status(g, t) != "unknown" for t in teach.terms_used(parsed.text)), sample.question
        if not parsed.is_update:
            result = execute(g, parsed)
            assert result.boolean or result.rows, sample.question
    ungrounded = execute(g, extract_sparql(teach.UNGROUNDED.reply))
    assert ungrounded.rows == []
    assert len(execute(g, teach.GROUNDED_QUERY).rows) == 2


def test_cost_estimate_matches_measured_prompt():
    from nl2sparql import build_messages
    from schema import describe_for_llm
    messages = build_messages("Who in Lisbon knows React?", describe_for_llm(fresh_graph()))
    tokens = sum(teach.estimate_tokens(m["content"]) for m in messages) + teach.CHAT_OVERHEAD
    assert 1200 < tokens < 1400                         # tokenizer count for this prompt is about 1,280
    assert 0.0002 < teach.estimate_cost(tokens) < 0.0003


# ------------------------------------------------------------------ the page


def learn_page(fake_reply=None, key=None) -> AppTest:
    """The Learn page on its own. A fake replaces the model call; nothing reaches OpenAI."""
    script = f"""
import sys; sys.path.insert(0, {str(SRC)!r})
import streamlit as st
import state, ui
from views import learn
calls = st.session_state.setdefault("fake_calls", [])
def fake_ask(question, api_key, **kwargs):
    calls.append(question)
    return {fake_reply!r}
learn.ask_model = fake_ask
state.init(); ui.load_css()
if {key!r}:
    st.session_state.setdefault("openai_key", {key!r})
learn.render()
"""
    app = AppTest.from_string(script, default_timeout=60).run()
    assert not app.exception, [e.message for e in app.exception]
    return app


def go(app, chapter):
    app.segmented_control(key="chapter").set_value(chapter).run()
    assert not app.exception, [e.message for e in app.exception]


def html(app) -> str:
    return "\n".join(el.proto.body for el in app.get("html"))


def test_chapters_open_in_order_with_next_buttons():
    app = learn_page()
    for title in ("Build the graph with RDF", "Ask with SPARQL", "Let an LLM write SPARQL"):
        next(b for b in app.button if b.label == f"Next: {title}").click().run()
        assert not app.exception
        assert f"<h2>{title}</h2>" in html(app)


def test_record_check_in_the_page():
    app = learn_page()
    next(b for b in app.button if b.label == "Check against the shapes").click().run()
    assert "Member of is missing" in html(app)
    next(b for b in app.button if b.label == "Show a valid version").click().run()
    next(b for b in app.button if b.label == "Check against the shapes").click().run()
    assert "No problems." in html(app)


def test_rdf_and_sparql_chapters_show_live_examples():
    app = learn_page()
    go(app, "rdf")
    assert "Karla Hamilton" in html(app) and "reports to" in html(app)
    app.selectbox(key="learn_thing").set_value("skill_rust").run()
    assert not app.exception
    go(app, "sparql")
    assert '<div class="kg-funnel">' in html(app)
    app.segmented_control(key="learn_funnel").set_value("Senior engineers who know Kubernetes").run()
    assert not app.exception


def test_llm_chapter_without_a_key_uses_example_replies_and_never_calls_out():
    app = learn_page(fake_reply="SELECT ?x WHERE { ?x ?p ?o }")
    go(app, "llm")
    send = next(b for b in app.button if b.label.startswith("Send to"))
    assert send.disabled
    page = html(app)
    assert "0 people found" in page and "ex:location" in page            # the grounding illustration
    assert "Valid SPARQL: a SELECT query" in page                        # steps 4-6 ran on the example
    assert any("Example reply" in c.value for c in app.caption)
    assert app.session_state["fake_calls"] == []


def test_update_example_is_checked_but_not_run():
    app = learn_page()
    go(app, "llm")
    app.pills(key="learn_question_pick").set_value("Move Karla Hamilton to the Lisbon office").run()
    assert "Changes the data" in html(app)
    assert any("Not run" in c.value for c in app.caption)
    assert len(app.session_state["graph"]) == 2077


def test_sending_uses_the_model_reply():
    reply = 'Sure!\n```sparql\nSELECT ?name WHERE { ?p ex:skillz "Go" ; foaf:name ?name }\n```'
    app = learn_page(fake_reply=reply, key="sk-test-not-real")
    go(app, "llm")
    app.pills(key="learn_question_pick").set_value("Ask your own question").run()
    app.text_input(key="learn_own_question").input("Who knows Go?").run()
    next(b for b in app.button if b.label.startswith("Send to")).click().run()
    assert not app.exception
    assert app.session_state["fake_calls"] == ["Who knows Go?"]
    page = html(app)
    assert "ex:skillz</code> doesn't exist in this graph" in page        # the invented term is caught
    assert any(c.value.startswith("Reply from") for c in app.caption)
    assert any("the sentence before the query" in c.value for c in app.caption)
