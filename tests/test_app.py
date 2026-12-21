"""UI tests: run the real Streamlit pages headlessly and click through them. No API calls."""
import pytest
from streamlit.testing.v1 import AppTest

from conftest import APP, SRC

EXAMPLE_PERSON = "employee_karla_hamilton"


def page(module: str) -> AppTest:
    """Run one page on its own, the way app.py runs it."""
    script = f"""
import sys; sys.path.insert(0, {str(SRC)!r})
import state, ui
from views import {module}
state.init(); ui.load_css()
{module}.render()
"""
    app = AppTest.from_string(script, default_timeout=60).run()
    assert not app.exception, [e.message for e in app.exception]
    return app


def html(app) -> list[str]:
    return [el.proto.body for el in app.get("html")]


def button(app, label):
    return next(b for b in app.button if b.label == label)


def example(app, title):
    return next(b for b in app.button if b.key and b.key.startswith("ex-") and b.label == title)


def run(app):
    app.run()
    assert not app.exception, [e.message for e in app.exception]
    return app


# ------------------------------------------------------------------ app shell

def test_app_starts_on_overview_without_a_key():
    app = AppTest.from_file(APP, default_timeout=60).run()
    assert not app.exception
    assert any('class="kg-triple"' in h and "leads" in h for h in html(app))   # the hero fact
    assert len(app.session_state["graph"]) == 2077
    assert "Learn how it's built" in [b.label for b in app.button]


# ------------------------------------------------------------------ overview

def test_overview_answers_the_showcase_questions():
    app = page("overview")
    gaps = app.dataframe[0].value
    assert list(gaps.columns) == ["project", "missing", "expert", "title"]
    assert set(gaps["project"]) <= {"Nimbus", "Quartz", "Ridge"}
    assert len(app.dataframe) == 6                    # four questions and two chart tables


def test_open_in_editor_loads_the_query():
    app = page("overview")
    next(b for b in app.button if b.key == "open-rare").click()
    run(app)
    assert "HAVING (COUNT(?person) <= 3)" in app.session_state["editor"]


# ------------------------------------------------------------------ explore

def test_explore_follows_links():
    app = page("explore")
    assert app.selectbox(key="focus").value == "company"
    app.selectbox(key="focus").set_value(EXAMPLE_PERSON)
    run(app)
    keys = [b.key for b in app.button if b.key and b.key.startswith("go-")]
    assert "go-employee-0-employee_jamie_gentry" in keys    # reports to
    next(b for b in app.button if b.key == "go-employee-0-employee_jamie_gentry").click()
    run(app)
    assert app.session_state["focus"] == "employee_jamie_gentry"
    assert any(b.label == "Karla Hamilton" for b in app.button)   # now listed as a direct report


@pytest.mark.parametrize("focus", ["project_atlas", "skill_rust", "department_engineering", "office_lisbon"])
def test_every_kind_can_be_focused(focus):
    app = page("explore")
    app.selectbox(key="focus").set_value(focus)
    run(app)
    app.segmented_control(key="hops").set_value(2)
    run(app)


# ------------------------------------------------------------------ query

def test_query_runs_as_you_type():
    app = page("query")
    assert len(app.dataframe[0].value) == 117
    app.text_area(key="editor").input('SELECT ?n WHERE { ?p foaf:name ?n ; org:basedAt/ex:city "Austin" }')
    run(app)
    assert 0 < len(app.dataframe[0].value) < 117


def test_every_example_runs():
    app = page("query")
    titles = [b.label for b in app.button if b.key and b.key.startswith("ex-")]
    assert len(titles) == 17
    for title in titles:
        example(app, title).click()
        run(app)
        assert not app.error, (title, [e.value for e in app.error])


def test_ask_shows_yes_or_no():
    app = page("query")
    example(app, "Does anyone in Austin know Rust?").click()
    run(app)
    assert any(h.startswith('<div class="kg-answer">') for h in html(app))


def test_insert_runs_on_click_and_restore_undoes_it():
    app = page("query")
    example(app, "Hire someone").click()
    run(app)
    assert not app.success                            # nothing runs until asked
    button(app, "Run update").click()
    run(app)
    assert "11 facts added" in app.success[0].value
    assert "Mira Patel" in app.dataframe[0].value["name"].tolist()
    button(app, "Restore original data").click()
    run(app)
    assert len(app.session_state["graph"]) == 2077 and not app.session_state["changed"]


def test_delete_waits_for_confirmation():
    app = page("query")
    example(app, "Move Karla Hamilton to Lisbon").click()
    run(app)
    button(app, "Run update").click()
    run(app)
    assert "removes data" in app.warning[0].value
    assert len(app.session_state["graph"]) == 2077    # not yet
    button(app, "Yes, run it").click()
    run(app)
    assert "1 fact added, 1 removed" in app.success[0].value


def test_cancel_and_editing_both_drop_a_pending_delete():
    app = page("query")
    example(app, "Remove Mira Patel again").click()
    run(app)
    button(app, "Run update").click()
    run(app)
    button(app, "Cancel").click()
    run(app)
    assert app.session_state["pending"] is None and not app.warning
    button(app, "Run update").click()
    run(app)
    app.text_area(key="editor").input("DELETE WHERE { ex:employee_karla_hamilton ?p ?o }")
    run(app)
    assert app.session_state["pending"] is None and "Yes, run it" not in [b.label for b in app.button]


def test_blocked_and_broken_queries_explain_themselves():
    app = page("query")
    app.text_area(key="editor").input("DROP ALL")
    run(app)
    assert "disabled" in app.error[0].value
    app.text_area(key="editor").input("SELECT ?x WHERE { ?x foaf:name }")
    run(app)
    assert "line 1" in app.error[0].value


def test_writing_a_query_needs_a_key_and_never_calls_out():
    app = page("query")
    assert button(app, "Write the query").disabled
    assert any("needs an OpenAI API key" in c.value for c in app.caption)


# ------------------------------------------------------------------ schema

def test_schema_lists_every_class():
    app = page("schema_page")
    sections = [h for h in html(app) if 'class="kg-class"' in h]
    assert len(sections) == 6
    assert any("ex:Employee" in s and "org:reportsTo" in s for s in sections)
    assert len(app.get("download_button")) == 3
