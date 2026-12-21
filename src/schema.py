# src/schema.py
"""Describe the data's shape, read from the SHACL shapes and the ontology.

The same description feeds the Schema page and the prompt for natural-language
questions, so documentation and model never drift apart from the data.
"""
from dataclasses import dataclass, field
from functools import lru_cache

from rdflib import RDF, RDFS, XSD, Graph, Namespace, URIRef
from rdflib.collection import Collection

from kg import KIND_BY_IRI, KINDS, Kind, label, ontology_graph, qname, shapes_graph

SH = Namespace("http://www.w3.org/ns/shacl#")
DATATYPES = {XSD.string: "text", XSD.date: "date (YYYY-MM-DD)", XSD.integer: "whole number"}


@dataclass(frozen=True)
class PropertyDoc:
    path: URIRef
    qname: str
    label: str
    note: str
    value: str                 # what the value is, in words
    target: Kind | None        # set when the value is another thing in the graph
    cardinality: str


@dataclass(frozen=True)
class ClassDoc:
    kind: Kind
    qname: str
    label: str
    comment: str
    properties: list[PropertyDoc] = field(default_factory=list)


def _cardinality(min_count, max_count) -> str:
    lo, hi = int(min_count or 0), (int(max_count) if max_count is not None else None)
    if lo == 1 and hi == 1:
        return "exactly one"
    if lo == 0 and hi == 1:
        return "optional"
    if lo >= 1 and hi is None:
        return "one or more"
    return "any number"


@lru_cache(maxsize=1)
def class_docs() -> tuple[ClassDoc, ...]:
    shapes, onto = shapes_graph(), ontology_graph()
    docs = []
    for shape in shapes.subjects(SH.targetClass, None):
        cls = shapes.value(shape, SH.targetClass)
        kind = KIND_BY_IRI.get(cls)
        if kind is None:
            continue
        props = []
        for prop in shapes.objects(shape, SH.property):
            path = shapes.value(prop, SH.path)
            target_cls = shapes.value(prop, SH["class"])
            target = KIND_BY_IRI.get(target_cls)
            allowed = shapes.value(prop, SH["in"])
            if target is not None:
                value = str(onto.value(target_cls, RDFS.label) or target.singular)   # the class's own name
            elif allowed is not None:
                value = "one of " + ", ".join(f'"{v}"' for v in Collection(shapes, allowed))
            else:
                value = DATATYPES.get(shapes.value(prop, SH.datatype), "value")
            note = str(onto.value(path, RDFS.comment) or shapes.value(prop, SH.description) or "")
            if allowed is not None:
                note = ""          # the allowed values already say it
            props.append((int(shapes.value(prop, SH.order) or 99), PropertyDoc(
                path=path, qname=qname(onto, path), label=str(onto.value(path, RDFS.label) or qname(onto, path)),
                note=note, value=value, target=target,
                cardinality=_cardinality(shapes.value(prop, SH.minCount), shapes.value(prop, SH.maxCount)))))
        docs.append(ClassDoc(kind=kind, qname=qname(onto, cls), label=str(onto.value(cls, RDFS.label)),
                             comment=str(onto.value(cls, RDFS.comment) or ""),
                             properties=[p for _, p in sorted(props, key=lambda item: item[0])]))
    order = {k.key: i for i, k in enumerate(KINDS)}
    return tuple(sorted(docs, key=lambda d: order[d.kind.key]))


def links() -> list[tuple[Kind, PropertyDoc]]:
    """Every link between two kinds of thing: (from kind, property)."""
    return [(doc.kind, p) for doc in class_docs() for p in doc.properties if p.target is not None]


def describe_for_llm(g: Graph) -> str:
    """A compact schema plus the names that exist, for the natural-language prompt."""
    lines = []
    for doc in class_docs():
        lines.append(f"{doc.qname} ({doc.label}): {doc.comment}")
        for p in doc.properties:
            target = f"-> {qname(g, p.target.iri)}" if p.target else p.value
            lines.append(f"  {p.qname} {target} [{p.cardinality}]" + (f"  # {p.note}" if p.note else ""))
    lines.append("")
    for kind in KINDS:
        if kind.key == "employee":
            continue
        names = sorted({label(g, s) for s in g.subjects(RDF.type, kind.iri)})
        lines.append(f"Existing {kind.plural}: " + ", ".join(names))
    return "\n".join(lines)
