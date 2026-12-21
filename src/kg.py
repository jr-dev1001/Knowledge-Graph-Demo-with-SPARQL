# src/kg.py
"""The dataset: loading it, and what each kind of thing in it is called and looks like."""
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from rdflib import OWL, RDF, RDFS, XSD, Graph, Namespace, URIRef
from rdflib.namespace import FOAF, ORG

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DATA_FILE = DATA_DIR / "company.ttl"
ONTOLOGY_FILE = DATA_DIR / "ontology.ttl"
SHAPES_FILE = DATA_DIR / "shapes.ttl"

EX = Namespace("http://example.org/")
PREFIXES = {"ex": EX, "foaf": FOAF, "org": ORG, "rdf": RDF, "rdfs": RDFS, "xsd": XSD, "owl": OWL}


@dataclass(frozen=True)
class Kind:
    """A class of thing in the graph, with the visual identity used everywhere in the app."""
    key: str
    iri: URIRef
    singular: str
    plural: str
    color: str        # validated categorical colours for the three main kinds, neutrals for structure
    shape: str        # vis-network shape; CSS draws the same shape for chips and buttons
    name_property: URIRef


KINDS = [
    Kind("employee", EX.Employee, "person", "people", "#338ced", "dot", FOAF.name),
    Kind("project", EX.Project, "project", "projects", "#e76624", "diamond", RDFS.label),
    Kind("skill", EX.Skill, "skill", "skills", "#00a888", "triangle", RDFS.label),
    Kind("department", EX.Department, "department", "departments", "#c7d0de", "hexagon", RDFS.label),
    Kind("office", EX.Office, "office", "offices", "#8e9bb2", "square", RDFS.label),
    Kind("category", EX.SkillCategory, "skill category", "skill categories", "#6f7d96", "dot", RDFS.label),
]
KIND_BY_KEY = {k.key: k for k in KINDS}
KIND_BY_IRI = {k.iri: k for k in KINDS}


def bind_prefixes(g: Graph) -> Graph:
    for prefix, ns in PREFIXES.items():
        g.bind(prefix, ns, override=True)
    return g


@lru_cache(maxsize=1)
def base_graph() -> Graph:
    """The committed dataset, parsed once per process. Never modified."""
    return bind_prefixes(Graph().parse(DATA_FILE, format="turtle"))


def fresh_graph() -> Graph:
    """A private copy for one browser session, so edits never leak between visitors."""
    g = bind_prefixes(Graph())
    for triple in base_graph():
        g.add(triple)
    return g


@lru_cache(maxsize=1)
def ontology_graph() -> Graph:
    return bind_prefixes(Graph().parse(ONTOLOGY_FILE, format="turtle"))


@lru_cache(maxsize=1)
def shapes_graph() -> Graph:
    return Graph().parse(SHAPES_FILE, format="turtle")


def kind_of(g: Graph, node) -> Kind | None:
    for t in g.objects(node, RDF.type):
        if t in KIND_BY_IRI:
            return KIND_BY_IRI[t]
    return None


def qname(g: Graph, node) -> str:
    if isinstance(node, URIRef):
        short = g.namespace_manager.normalizeUri(node)
        return short if not short.startswith("<") else str(node)
    return str(node)


def label(g: Graph, node) -> str:
    kind = kind_of(g, node)
    props = (kind.name_property,) if kind else (FOAF.name, RDFS.label)
    for prop in props:
        value = g.value(node, prop)
        if value is not None:
            return str(value)
    return qname(g, node)


def local_name(node) -> str:
    return str(node).rsplit("/", 1)[-1]


def entities(g: Graph, kinds=None) -> list[tuple[URIRef, str, Kind]]:
    """All things of the given kinds as (iri, label, kind), sorted by kind then label."""
    out = []
    for kind in KINDS:
        if kinds and kind.key not in kinds:
            continue
        found = [(s, label(g, s), kind) for s in set(g.subjects(RDF.type, kind.iri))]
        out += sorted(found, key=lambda item: item[1].lower())
    return out


def counts(g: Graph) -> dict[str, int]:
    return {k.key: len(set(g.subjects(RDF.type, k.iri))) for k in KINDS}
