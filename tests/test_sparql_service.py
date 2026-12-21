import pytest

from kg import fresh_graph
from sparql_service import QueryError, execute, parse


@pytest.fixture
def graph():
    return fresh_graph()


@pytest.mark.parametrize("query, kind", [
    ("SELECT ?s WHERE { ?s a ex:Employee }", "SELECT"),
    ("PREFIX ex: <http://example.org/>\nSELECT ?s WHERE { ?s a ex:Project }", "SELECT"),
    ("# a comment first\nselect ?s where { ?s a ex:Skill }", "SELECT"),
    ("ASK { ex:employee_karla_hamilton a ex:Employee }", "ASK"),
    ("CONSTRUCT { ?a ex:collaboratesWith ?b } WHERE { ?a ex:worksOn ?p . ?b ex:worksOn ?p }", "CONSTRUCT"),
    ("DESCRIBE ex:project_atlas", "DESCRIBE"),
    ('INSERT DATA { ex:x foaf:name "X" }', "UPDATE"),
])
def test_classifies_by_parsing_not_first_word(query, kind):
    assert parse(query).kind == kind


@pytest.mark.parametrize("query, destructive", [
    ('INSERT DATA { ex:x foaf:name "X" }', False),
    ('INSERT { ?p ex:level "Senior" } WHERE { ?p ex:level "Mid" }', False),
    ('DELETE DATA { ex:employee_karla_hamilton ex:level "Junior" }', True),
    ("DELETE WHERE { ex:employee_karla_hamilton ?p ?o }", True),
    ('DELETE { ?p ex:level ?l } INSERT { ?p ex:level "Mid" } WHERE { ?p ex:level ?l }', True),
])
def test_flags_updates_that_remove_data(query, destructive):
    assert parse(query).destructive is destructive


@pytest.mark.parametrize("query", [
    "INSERT DATA { ex:a ex:b ex:c } ; LOAD <file:///etc/passwd>",
    "SELECT * WHERE { SERVICE <http://example.com/sparql> { ?s ?p ?o } }",
    "SELECT * FROM <file:///etc/passwd> WHERE { ?s ?p ?o }",
    "INSERT { ?s ?p ?o } USING <file:///etc/passwd> WHERE { ?s ?p ?o }",
    "DROP ALL",
    "CLEAR DEFAULT",
])
def test_blocks_operations_that_read_files_urls_or_wipe_graphs(query):
    with pytest.raises(QueryError, match="disabled"):
        parse(query)


def test_load_never_reaches_the_file_system(graph, tmp_path):
    secret = tmp_path / "secret.ttl"
    secret.write_text('<http://x/s> <http://x/p> "leaked" .\n')
    with pytest.raises(QueryError):
        execute(graph, f"INSERT DATA {{ ex:a ex:b ex:c }} ; LOAD <file://{secret}>")
    assert "leaked" not in {str(o) for o in graph.objects()}


def test_syntax_errors_are_readable():
    with pytest.raises(QueryError, match=r"line 1, column \d+"):
        parse("SELECT ?x WHERE { ?x foaf:name }")


def test_select_returns_short_names_and_numbers(graph):
    result = execute(graph, """SELECT ?p ?budget WHERE { ?p ex:budget ?budget ; rdfs:label "Atlas" }""")
    assert result.columns == ["p", "budget"]
    assert result.rows == [{"p": "ex:project_atlas", "budget": 1_200_000}]


def test_property_paths_follow_the_reporting_line(graph):
    result = execute(graph, """SELECT ?name WHERE {
        ex:employee_karla_hamilton org:reportsTo+ ?m . ?m foaf:name ?name }""")
    names = {row["name"] for row in result.rows}
    assert "Paul Sweeney" in names and len(names) == 3     # manager, head of Data & AI, CEO


def test_ask_and_construct(graph):
    assert execute(graph, 'ASK { ?p org:basedAt/ex:city "Lisbon" ; ex:hasSkill/rdfs:label "React" }').boolean
    constructed = execute(graph, "CONSTRUCT { ?p ex:ledBy ?e } WHERE { ?e ex:leads ?p }")
    assert len(constructed.rows) == 18 and len(constructed.graph) == 18


def test_update_reports_added_and_removed_triples(graph):
    added = execute(graph, 'INSERT DATA { ex:mugen a ex:Employee ; foaf:name "Mugen" ; ex:level "Mid" }')
    assert (added.added, added.removed) == (3, 0)
    removed = execute(graph, "DELETE WHERE { ex:mugen ?p ?o }")
    assert (removed.added, removed.removed) == (0, 3)


def test_each_session_gets_its_own_copy(graph):
    original = len(fresh_graph())
    execute(graph, "DELETE WHERE { ex:employee_karla_hamilton ?p ?o }")
    assert len(graph) < original and len(fresh_graph()) == original
