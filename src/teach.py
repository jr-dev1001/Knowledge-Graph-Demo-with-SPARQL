# src/teach.py
"""Content and live helpers for the Learn page.

Everything shown on that page comes from the project's real files or runs on the
live graph: excerpts are cut from ontology.ttl, shapes.ttl and generate_data.py
when the page loads, so the page can't drift from the code it explains.
"""
import math
import re
import textwrap
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from rdflib import RDF, Graph, URIRef
from rdflib.namespace import SH

from kg import KIND_BY_IRI, ONTOLOGY_FILE, PREFIXES, ROOT, SHAPES_FILE, ontology_graph, qname, shapes_graph
from schema import class_docs

GENERATOR_FILE = ROOT / "scripts" / "generate_data.py"
PREFIX_HEADER = "".join(f"@prefix {p}: <{ns}> .\n" for p, ns in PREFIXES.items())
STANDARD = {"rdf", "rdfs", "xsd", "owl"}

# gpt-4o-mini list prices (USD per token), for the estimates on the page.
PRICE_IN, PRICE_OUT = 0.15 / 1_000_000, 0.60 / 1_000_000
CHARS_PER_TOKEN = 3.7          # measured on this project's prompt with the model's tokenizer
CHAT_OVERHEAD = 7              # tokens the chat format adds around the messages
TYPICAL_REPLY_TOKENS = 80


# ---------------------------------------------------------------- source excerpts

@lru_cache(maxsize=4)
def source_blocks(path: Path) -> dict[str, str]:
    """Split a hand-written Turtle file into its statements, keyed by subject (e.g. "ex:Employee")."""
    blocks, current = {}, []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not current:
            if not line.strip() or line.startswith(("#", "@prefix", " ")):
                continue
            current = [line]
        else:
            current.append(line)
        if line.rstrip().endswith(" .") or line.rstrip() == ".":
            blocks[current[0].split()[0]] = "\n".join(current)
            current = []
    return blocks


def ontology_block(*subjects: str) -> str:
    blocks = source_blocks(ONTOLOGY_FILE)
    return "\n\n".join(blocks[s] for s in subjects)


def ontology_terms() -> list[str]:
    """Every term the ontology file defines or describes, classes first."""
    blocks = source_blocks(ONTOLOGY_FILE)
    terms = [t for t in blocks if ":" in t and not t.startswith("<")]
    return sorted(terms, key=lambda t: (" a owl:Class" not in blocks[t], terms.index(t)))


def shape_excerpt(shape: str = "ex:EmployeeShape", lines: int = 8) -> str:
    """The first lines of a shape, closed with "." so the excerpt is still valid Turtle."""
    text = source_blocks(SHAPES_FILE)[shape].splitlines()
    if len(text) <= lines:
        return "\n".join(text)
    head = text[:lines]
    head[-1] = head[-1].rstrip().rstrip(",").rstrip() + " ."
    rest = sum("sh:path" in ln for ln in text[lines:])
    head.append(f"# {rest} more properties in data/shapes.ttl")
    return "\n".join(head)


@lru_cache(maxsize=1)
def generator_excerpt() -> str:
    """The loop in scripts/generate_data.py that writes every person as triples."""
    lines = GENERATOR_FILE.read_text(encoding="utf-8").splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.strip() == "for person in self.people:")
    end = next(i for i in range(start, len(lines)) if lines[i].strip() == "return g")
    return textwrap.dedent("\n".join(lines[start:end]))


def subject_turtle(g: Graph, node: URIRef) -> tuple[str, int]:
    """Everything stated about one thing, as Turtle without the prefix lines. Returns (text, triple count)."""
    sub = Graph()
    for prefix, ns in PREFIXES.items():
        sub.bind(prefix, ns)
    for p, o in g.predicate_objects(node):
        sub.add((node, p, o))
    text = sub.serialize(format="turtle")
    body = "\n".join(ln for ln in text.splitlines() if not ln.startswith("@prefix")).strip()
    return body, len(sub)


# ---------------------------------------------------------------- terms

_STRING = re.compile(r'"(?:[^"\\]|\\.)*"')
_TERM = re.compile(r"(?<![\w:/#<])(" + "|".join(PREFIXES) + r"):([A-Za-z_][\w\-]*)")


def terms_used(text: str) -> list[str]:
    """Prefixed names (ex:hasSkill, org:reportsTo, ...) in a query or Turtle snippet, in order."""
    return list(dict.fromkeys(f"{p}:{n}" for p, n in _TERM.findall(_STRING.sub('""', text))))


def term_status(g: Graph, term: str) -> str:
    """'ontology' if the ontology defines it, 'data' if the graph uses it, 'standard', or 'unknown'."""
    prefix, name = term.split(":", 1)
    if prefix in STANDARD:
        return "standard"
    iri = URIRef(f"{PREFIXES[prefix]}{name}")
    onto = ontology_graph()
    if (iri, None, None) in onto or (None, iri, None) in onto or (None, None, iri) in onto:
        return "ontology"
    if (iri, None, None) in g or (None, iri, None) in g or (None, None, iri) in g:
        return "data"
    return "unknown"


# ---------------------------------------------------------------- checking a record with SHACL

@dataclass
class Issue:
    subject: str
    prop: str
    message: str


@dataclass
class RecordCheck:
    error: str | None = None
    issues: list[Issue] = field(default_factory=list)
    untyped: list[str] = field(default_factory=list)       # subjects no shape applies to
    unknown: list[str] = field(default_factory=list)       # predicates/classes not in the ontology
    triples: int = 0

    @property
    def valid(self) -> bool:
        return not (self.error or self.issues or self.untyped or self.unknown)


def _property_doc(kind_iri, path):
    for doc in class_docs():
        if doc.kind.iri == kind_iri:
            return doc, next((p for p in doc.properties if p.path == path), None)
    return None, None


def _a(noun: str) -> str:
    return ("an " if noun[:1].lower() in "aeiou" else "a ") + noun


def _plain(results: Graph, r, data: Graph, focus) -> str:
    path = results.value(r, SH.resultPath)
    component = str(results.value(r, SH.sourceConstraintComponent)).rsplit("#", 1)[-1]
    value = results.value(r, SH.value)
    kind_iri = next((t for t in data.objects(focus, RDF.type) if t in KIND_BY_IRI), None)
    doc, prop = _property_doc(kind_iri, path)
    if prop is None:
        return str(results.value(r, SH.resultMessage))
    name, term, cls = prop.label.capitalize(), qname(data, path), doc.label.lower()
    if component == "MinCountConstraintComponent":
        if prop.target:
            return f"{name} is missing. Every {cls} must be linked to {_a(prop.value.lower())} with {term}."
        return f"{name} is missing. Every {cls} must have one ({prop.value})."
    if component == "MaxCountConstraintComponent":
        n = len(set(data.objects(focus, path)))
        return f"{name} has {n} values, but {_a(cls)} can only have one."
    if component == "DatatypeConstraintComponent":
        return f'{name} must be {_a(prop.value)}, and "{value}" isn\'t one.'
    if component == "InConstraintComponent":
        return f'{name} must be {prop.value}. "{value}" isn\'t allowed.'
    if component == "ClassConstraintComponent":
        return f"{name} must point to {_a(prop.value.lower())}, and {qname(data, value)} isn't one."
    return str(results.value(r, SH.resultMessage))


def check_record(g: Graph, turtle: str) -> RecordCheck:
    """Validate new triples together with the graph, and explain any problem in plain words."""
    from pyshacl import validate   # imported here: only this demo needs it

    try:
        record = Graph().parse(data=PREFIX_HEADER + turtle, format="turtle")
    except Exception as err:  # rdflib raises several parser types
        text = str(err)
        line = re.search(r"at line (\d+)", text)
        reason = re.search(r"Bad syntax \((.*?)\) at \^", text, re.S)
        where = f" (line {int(line.group(1)) - PREFIX_HEADER.count(chr(10))})" if line else ""
        why = reason.group(1) if reason else "check for a missing ; or . at the end of a line"
        return RecordCheck(error=f"This isn't valid Turtle yet{where}: {why}.")
    if not len(record):
        return RecordCheck(error="Write at least one triple.")

    check = RecordCheck(triples=len(record))
    subjects = set(record.subjects())
    for s in subjects:
        if not any(t in KIND_BY_IRI for t in list(record.objects(s, RDF.type)) + list(g.objects(s, RDF.type))):
            check.untyped.append(qname(g, s))
    for p in set(record.predicates()) | set(record.objects(None, RDF.type)):
        term = qname(g, p)
        if term_status(g, term) == "unknown":
            check.unknown.append(term)

    data = Graph()
    data += g
    data += record
    _, results, _ = validate(data, shacl_graph=shapes_graph())
    for r in results.subjects(RDF.type, SH.ValidationResult):
        focus = results.value(r, SH.focusNode)
        if focus in subjects:
            check.issues.append(Issue(qname(g, focus), qname(g, results.value(r, SH.resultPath)),
                                      _plain(results, r, data, focus)))
    check.issues.sort(key=lambda i: (i.subject, i.prop))
    return check


BROKEN_RECORD = """ex:employee_sam_okafor a ex:Employee ;
    foaf:name "Sam Okafor" ;
    ex:jobTitle "Data Engineer" ;
    ex:level "Intern" ;
    ex:hireDate "next spring" ;
    org:basedAt ex:office_lisbon, ex:office_berlin ;
    ex:favouriteColour "teal" ;
    ex:hasSkill ex:skill_python .
"""

VALID_RECORD = """ex:employee_sam_okafor a ex:Employee ;
    foaf:name "Sam Okafor" ;
    ex:jobTitle "Data Engineer" ;
    ex:level "Mid" ;
    ex:hireDate "2027-03-01"^^xsd:date ;
    org:memberOf ex:department_data ;
    org:basedAt ex:office_lisbon ;
    org:reportsTo ex:employee_melissa_reeves ;
    ex:hasSkill ex:skill_python, ex:skill_sql .
"""


# ---------------------------------------------------------------- how a query narrows down

FUNNELS = {
    "Who in Lisbon knows React?": ["?person a ex:Employee .",
                                   '?person org:basedAt/ex:city "Lisbon" .',
                                   '?person ex:hasSkill/rdfs:label "React" .'],
    "Senior engineers who know Kubernetes": ["?person a ex:Employee .",
                                             "?person org:memberOf ex:department_engineering .",
                                             '?person ex:level "Senior" .',
                                             "?person ex:hasSkill ex:skill_kubernetes ."],
}


def funnel(g: Graph, patterns: list[str]) -> list[tuple[str, int]]:
    """How many people match after each added pattern."""
    out = []
    for i in range(1, len(patterns) + 1):
        where = "\n".join(patterns[:i])
        row = next(iter(g.query(f"SELECT (COUNT(DISTINCT ?person) AS ?n) WHERE {{ {where} }}")))
        out.append((patterns[i - 1], int(row[0])))
    return out


def funnel_query(patterns: list[str]) -> str:
    body = "\n".join(f"  {p}" for p in patterns)
    return f"SELECT ?name WHERE {{\n{body}\n  ?person foaf:name ?name .\n}}\nORDER BY ?name\n"


# ---------------------------------------------------------------- the LLM step

def estimate_tokens(text: str) -> int:
    return max(1, math.ceil(len(text) / CHARS_PER_TOKEN))


def estimate_cost(input_tokens: int, output_tokens: int = TYPICAL_REPLY_TOKENS) -> float:
    return input_tokens * PRICE_IN + output_tokens * PRICE_OUT


@dataclass(frozen=True)
class Sample:
    question: str
    reply: str          # a typical reply, written for the page (not a recorded model call)
    shows: str          # what this example teaches


SAMPLES = [
    Sample("Which active projects need Kubernetes?",
           """```sparql
PREFIX ex: <http://example.org/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

SELECT ?project ?lead WHERE {
  ?p a ex:Project ;
     rdfs:label ?project ;
     ex:status "Active" ;
     ex:requiresSkill ?skill .
  ?skill rdfs:label "Kubernetes" .
  OPTIONAL { ?leader ex:leads ?p ; foaf:name ?lead . }
}
ORDER BY ?project
```""",
           "The reply comes in a code block with its own PREFIX lines. Both are removed, and the app's "
           "prefixes apply."),
    Sample("How many people work in each office?",
           """Here is a query that counts the employees in each office:

```sparql
SELECT ?office (COUNT(?person) AS ?people) WHERE {
  ?person a ex:Employee ;
          org:basedAt ?o .
  ?o rdfs:label ?office .
}
GROUP BY ?office
ORDER BY DESC(?people)
```

It groups people by the office they are based at.""",
           "The model added sentences around the query even though it was told not to. Only the query is "
           "kept."),
    Sample("Is anyone in Austin an expert in Python?",
           """ASK {
  ?person org:basedAt ?office ;
          ex:expertIn ?skill .
  ?office ex:city "Austin" .
  ?skill rdfs:label "Python" .
}""",
           "A yes-or-no question becomes ASK, as the instructions say."),
    Sample("Who could fill the Financial Modeling gap on Nimbus?",
           """SELECT ?name ?title ?department WHERE {
  ?skill rdfs:label "Financial Modeling" .
  ?person ex:expertIn ?skill ;
          foaf:name ?name ;
          ex:jobTitle ?title ;
          org:memberOf/rdfs:label ?department .
  FILTER NOT EXISTS { ?person ex:worksOn ?p . ?p rdfs:label "Nimbus" }
}
ORDER BY ?name""",
           "The names Financial Modeling and Nimbus are spelled exactly as in the graph, because the prompt "
           "lists them."),
    Sample("Move Karla Hamilton to the Lisbon office",
           """DELETE { ?p org:basedAt ?old }
INSERT { ?p org:basedAt ex:office_lisbon }
WHERE {
  ?p foaf:name "Karla Hamilton" ;
     org:basedAt ?old .
}""",
           "This request changes the data, so the app never runs the query by itself. You read it first and "
           "run it from the editor."),
]

UNGROUNDED = Sample("Who in Lisbon knows React?",
                    """SELECT ?name WHERE {
  ?person a foaf:Person ;
          foaf:name ?name ;
          ex:location "Lisbon" ;
          ex:skill "React" .
}""",
                    "")
GROUNDED_QUERY = """SELECT ?name ?title WHERE {
  ?person a ex:Employee ; foaf:name ?name ; ex:jobTitle ?title ;
          org:basedAt ?office ; ex:hasSkill ?skill .
  ?office ex:city "Lisbon" .
  ?skill rdfs:label "React" .
}
ORDER BY ?name"""
