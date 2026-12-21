"""The dataset, its schema and the diagrams drawn from it."""
import json
import subprocess
import sys

from pyshacl import validate
from rdflib import RDF
from rdflib.namespace import FOAF

from kg import EX, KINDS, ROOT, counts, fresh_graph, shapes_graph
from schema import class_docs, describe_for_llm, links
from visualizer import company, graph_html, neighbourhood, schema_html


def test_data_matches_the_shapes():
    conforms, _, report = validate(fresh_graph(), shacl_graph=shapes_graph())
    assert conforms, report


def test_generator_reproduces_the_committed_data():
    """company.ttl is generated from a fixed seed; regenerating must give the same file."""
    run = subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_data.py"), "--check"],
                         capture_output=True, text=True)
    assert run.returncode == 0, run.stdout + run.stderr


def test_counts_and_names():
    g = fresh_graph()
    assert counts(g) == {"employee": 117, "project": 18, "skill": 44, "department": 9, "office": 5,
                         "category": 8}
    names = [str(n) for n in g.objects(None, FOAF.name)]
    assert len(names) == len(set(names)) == 117
    assert "Tina Turner" not in names                     # no famous people in a fictional company


def test_the_showcase_questions_have_interesting_answers():
    g = fresh_graph()
    gaps = g.query("""SELECT ?p ?s WHERE { ?p ex:requiresSkill ?s
                      FILTER NOT EXISTS { ?m ex:worksOn ?p ; ex:hasSkill ?s } }""")
    assert 1 <= len(gaps) <= 5
    leads = {lead for lead in g.objects(None, EX.leads)}
    assert len(leads) == 18                               # every project has a lead
    for e in g.subjects(EX.leads, None):
        assert str(g.value(e, EX.level)) in {"Senior", "Staff", "Principal", "Manager"}


def test_schema_documents_every_kind_and_feeds_the_prompt():
    assert {doc.kind.key for doc in class_docs()} == {k.key for k in KINDS}
    assert len(links()) == 11
    text = describe_for_llm(fresh_graph())
    assert "org:reportsTo" in text and "Lisbon office" in text and "Atlas" in text


def test_neighbourhood_keeps_the_focus_and_respects_filters():
    g = fresh_graph()
    focus = EX.employee_karla_hamilton
    one, _ = neighbourhood(g, focus, 1, {"employee", "skill", "department", "office", "project"})
    assert one[focus] == 0 and EX.employee_jamie_gentry in one and EX.department_data in one
    people_only, _ = neighbourhood(g, focus, 2, {"employee"})
    assert all((n, RDF.type, EX.Employee) in g for n in people_only)
    capped, _ = neighbourhood(g, EX.department_engineering, 2, {k.key for k in KINDS}, limit=40)
    assert len(capped) <= 40


def test_company_view_leaves_out_skills():
    g = fresh_graph()
    nodes, edges = company(g)
    assert not any((n, RDF.type, EX.Skill) in g for n in nodes)
    assert len(nodes) == 117 + 18 + 9 + 5 and edges


def test_diagrams_are_self_contained_and_write_no_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    g = fresh_graph()
    html = graph_html(g, *neighbourhood(g, EX.project_atlas, 1, {"employee", "skill"}), focus=EX.project_atlas)
    for page in (html, schema_html(counts(g))):
        assert "cdnjs" not in page and "jsdelivr" not in page and "unpkg" not in page   # works offline
        assert "vis.Network" in page
    assert json.dumps("Nicholas Carr") in html         # the project lead is drawn and named
    assert list(tmp_path.iterdir()) == []


def test_names_cannot_break_out_of_the_diagram_script():
    g = fresh_graph()
    from sparql_service import execute
    execute(g, 'INSERT DATA { ex:x a ex:Skill ; rdfs:label "</script><script>alert(1)</script>" }')
    html = graph_html(g, {EX.x: 0}, [], focus=EX.x)
    assert "</script><script>alert" not in html
