# src/visualizer.py
"""Interactive network diagrams drawn with vis-network, styled to match the app.

Each kind of thing has its own shape and colour (see kg.KINDS). Facts with a
literal value (names, dates, budgets) appear in the hover card rather than as
nodes. The page is self-contained: vis-network is inlined from src/assets, so
it works offline, and nothing is written to disk.
"""
import json
from collections import Counter
from functools import lru_cache
from pathlib import Path

from rdflib import RDF, Graph, URIRef
from rdflib.namespace import ORG

from kg import EX, KINDS, Kind, base_graph, kind_of, label, qname
from schema import class_docs, links

ASSETS = Path(__file__).resolve().parent / "assets"

CANVAS, TEXT, MUTED, ACCENT, EDGE = "#121c30", "#e6ebf3", "#97a3b8", "#9db2ff", "#3a4a6b"
EDGE_NEAR, EDGE_FAR = "#6577a0", "#2b3a58"     # around a focused thing: its own links, then the rest

# How each link is drawn and described. Colour stays neutral: colour belongs to kinds of thing.
PREDICATES = {
    ORG.reportsTo: ("reports to", 1.6, False),
    ORG.headOf: ("heads", 2.4, False),
    ORG.memberOf: ("member of", 0.8, False),
    ORG.basedAt: ("based at", 0.8, [3, 5]),
    EX.leads: ("leads", 2.6, False),
    EX.worksOn: ("works on", 1.2, False),
    EX.expertIn: ("expert in", 2.0, False),
    EX.hasSkill: ("has skill", 0.9, False),
    EX.ownedBy: ("owned by", 1.4, False),
    EX.requiresSkill: ("needs", 1.2, [6, 4]),
    EX.inCategory: ("in category", 0.8, [2, 4]),
}
# A stronger statement hides the weaker one it implies, so each pair is drawn once.
IMPLIES = {EX.expertIn: EX.hasSkill, EX.leads: EX.worksOn, ORG.headOf: ORG.memberOf}

BASE_SIZE = {"employee": 11, "project": 17, "skill": 12, "department": 24, "office": 19, "category": 12}

COMPANY_KINDS = {"employee", "project", "department", "office"}
COMPANY_PREDICATES = {ORG.reportsTo, ORG.headOf, ORG.memberOf, ORG.basedAt, EX.leads, EX.worksOn, EX.ownedBy}


@lru_cache(maxsize=1)
def _vis_js() -> str:
    return (ASSETS / "vis-network.min.js").read_text(encoding="utf-8")


def _links_between(g: Graph, nodes: set, predicates=None) -> list[tuple]:
    edges = []
    for s, p, o in g:
        if p in PREDICATES and s in nodes and o in nodes and (predicates is None or p in predicates):
            edges.append((s, p, o))
    stated = set(edges)
    return [(s, p, o) for s, p, o in edges
            if not any(IMPLIES.get(q) == p and (s, q, o) in stated for q in IMPLIES)]


def neighbourhood(g: Graph, focus: URIRef, hops: int, kinds: set[str], limit: int = 110):
    """The focus plus everything within `hops` links of it, keeping only the given kinds."""
    distance = {focus: 0}
    frontier = [focus]
    for hop in range(1, hops + 1):
        found = []
        for node in frontier:
            for p, o in g.predicate_objects(node):
                if p in PREDICATES:
                    found.append(o)
            for s, p in g.subject_predicates(node):
                if p in PREDICATES:
                    found.append(s)
        found = [n for n in dict.fromkeys(found) if n not in distance and (kind := kind_of(g, n))
                 and kind.key in kinds]
        # When the second ring is large, keep the most connected things.
        room = limit - len(distance)
        if len(found) > room:
            found = sorted(found, key=lambda n: -len(set(g.predicate_objects(n))))[:max(room, 0)]
        for n in found:
            distance[n] = hop
        frontier = found
    nodes = set(distance)
    return distance, _links_between(g, nodes)


def company(g: Graph):
    """Everyone, every project, department and office, with the links between them."""
    nodes = {s for k in KINDS if k.key in COMPANY_KINDS for s in g.subjects(RDF.type, k.iri)}
    return {n: 1 for n in nodes}, _links_between(g, nodes, COMPANY_PREDICATES)


def _money(value) -> str:
    return f"${int(value):,}"


def _card(g: Graph, node, kind: Kind) -> str:
    """Hover text for a node: the facts with literal values, in plain words."""
    name = label(g, node)
    if kind.key == "employee":
        dept, office = g.value(node, ORG.memberOf), g.value(node, ORG.basedAt)
        return "\n".join([name, str(g.value(node, EX.jobTitle) or ""),
                          f"{label(g, dept) if dept else ''}, {label(g, office) if office else ''}".strip(", "),
                          f"Joined {g.value(node, EX.hireDate)}"])
    if kind.key == "project":
        status, budget = g.value(node, EX.status), g.value(node, EX.budget)
        return "\n".join(filter(None, [name, f"{status} project, budget {_money(budget)}" if budget else str(status),
                                       str(g.value(node, EX.summary) or "")]))
    if kind.key == "skill":
        category = g.value(node, EX.inCategory)
        holders = len(set(g.subjects(EX.hasSkill, node)))
        return f"{name}\n{label(g, category) if category else ''}\n{holders} people have it"
    if kind.key in ("department", "office"):
        prop = ORG.memberOf if kind.key == "department" else ORG.basedAt
        return f"{name}\n{len(set(g.subjects(prop, node)))} people"
    return name


def _page(nodes: list, edges: list, options: dict, height: int) -> str:
    # "<\/" keeps a name such as "</script>" (anyone can insert one) from ending the script block.
    data = json.dumps({"nodes": nodes, "edges": edges, "options": options}).replace("</", "<\\/")
    return f"""<!doctype html>
<html><head><meta charset="utf-8">
<style>
@font-face {{ font-family: "IBM Plex Sans"; src: url("/app/static/fonts/IBMPlexSans-Variable.woff2") format("woff2");
             font-weight: 100 700; }}
html, body {{ margin: 0; height: {height}px; background: {CANVAS}; overflow: hidden; }}
#net {{ position: absolute; inset: 0;
        background-image: radial-gradient(rgba(157, 178, 255, .10) 1px, transparent 1.3px);
        background-size: 22px 22px; }}
div.vis-tooltip {{ position: absolute; visibility: hidden; z-index: 5; pointer-events: none; max-width: 320px;
                   padding: 9px 12px; white-space: pre-line; font: 13px/1.5 "IBM Plex Sans", system-ui, sans-serif;
                   color: {TEXT}; background: #1b2741; border: 1px solid #2e3d5c; border-radius: 8px;
                   box-shadow: 0 12px 30px rgba(3, 8, 20, .5); }}
div.vis-tooltip::first-line {{ font-weight: 600; }}
.hint {{ position: absolute; right: 14px; bottom: 10px; font: 12px "IBM Plex Sans", system-ui, sans-serif;
         color: {MUTED}; pointer-events: none; }}
</style></head>
<body><div id="net" role="img" aria-label="Network diagram"></div>
<div class="hint">Scroll to zoom, drag to move, hover for details</div>
<script>{_vis_js()}</script>
<script>
const spec = {data};
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
function draw() {{
  const network = new vis.Network(document.getElementById("net"),
    {{ nodes: new vis.DataSet(spec.nodes), edges: new vis.DataSet(spec.edges) }}, spec.options);
  network.once("stabilizationIterationsDone", () => {{
    network.setOptions({{ physics: false }});
    network.fit(reduceMotion ? {{}} : {{ animation: {{ duration: 450, easingFunction: "easeOutQuad" }} }});
  }});
}}
// Wait for the font so labels are drawn in it (canvas text isn't re-rendered later).
(document.fonts ? document.fonts.load('13px "IBM Plex Sans"') : Promise.resolve()).then(draw, draw);
</script></body></html>"""


def _options(node_count: int, spacing: int = 110) -> dict:
    return {
        "autoResize": True,
        "physics": {
            "solver": "forceAtlas2Based",
            "forceAtlas2Based": {"gravitationalConstant": -70 if node_count < 60 else -45,
                                 "centralGravity": 0.012, "springLength": spacing, "springConstant": 0.06,
                                 "avoidOverlap": 0.6},
            "stabilization": {"iterations": 260, "fit": True},
        },
        "interaction": {"hover": True, "tooltipDelay": 80, "hideEdgesOnDrag": node_count > 120,
                        "navigationButtons": False, "keyboard": False},
        "nodes": {"font": {"color": TEXT, "size": 13, "face": "IBM Plex Sans, system-ui, sans-serif",
                           "strokeWidth": 4, "strokeColor": CANVAS},
                  "borderWidth": 1.5, "borderWidthSelected": 3},
        "edges": {"arrows": {"to": {"enabled": True, "scaleFactor": 0.4}},
                  "color": {"color": EDGE, "highlight": ACCENT, "hover": ACCENT, "inherit": False},
                  "smooth": {"type": "continuous", "roundness": 0.35},
                  "selectionWidth": 1.5, "hoverWidth": 0.8},
    }


def graph_html(g: Graph, distance: dict, edges: list, focus=None, height: int = 620,
               label_kinds=None, label_size: int = 13) -> str:
    """Draw a set of nodes (with their hop distance) and the links between them.

    A large graph is shown zoomed out, so its labels need a larger `label_size` to stay readable.
    """
    degree = Counter([s for s, _, _ in edges] + [o for _, _, o in edges])
    vis_nodes = []
    for node in distance:
        kind = kind_of(g, node)
        if kind is None:
            continue
        size = BASE_SIZE[kind.key] + min(9, degree[node] * 0.35)
        show_label = label_kinds is None or kind.key in label_kinds or node == focus
        entry = {"id": str(node), "shape": kind.shape, "size": round(size, 1), "title": _card(g, node, kind),
                 "color": {"background": kind.color, "border": kind.color,
                           "highlight": {"background": kind.color, "border": ACCENT},
                           "hover": {"background": kind.color, "border": ACCENT}}}
        if show_label:
            entry["label"] = label(g, node)
        if node == focus:
            entry.update(size=round(size * 1.5, 1), borderWidth=4,
                         font={"size": 16, "color": TEXT, "strokeWidth": 5, "strokeColor": CANVAS},
                         color={"background": kind.color, "border": ACCENT,
                                "highlight": {"background": kind.color, "border": ACCENT}})
        vis_nodes.append(entry)
    vis_edges = []
    for s, p, o in edges:
        words, width, dashes = PREDICATES[p]
        edge = {"from": str(s), "to": str(o), "width": width, "dashes": dashes,
                "title": f"{label(g, s)} {words} {label(g, o)}"}
        if focus is not None:
            near = focus in (s, o)
            edge["color"] = {"color": EDGE_NEAR if near else EDGE_FAR, "highlight": ACCENT, "hover": ACCENT}
            edge["width"] = width * (1.3 if near else 0.6)
        vis_edges.append(edge)
    spacing = 95 if len(vis_nodes) > 80 else 120
    options = _options(len(vis_nodes), spacing)
    options["nodes"]["font"].update(size=label_size, strokeWidth=max(4, label_size // 3))
    return _page(vis_nodes, vis_edges, options, height)


def schema_html(counts: dict[str, int], height: int = 460) -> str:
    """The classes and the links between them, as a diagram, named as on the Schema page."""
    names = {doc.kind.key: doc.label for doc in class_docs()}
    nodes = [{"id": k.key, "label": f"{names.get(k.key, k.singular.capitalize())}\n{counts.get(k.key, 0)}",
              "shape": k.shape, "size": 22, "color": {"background": k.color, "border": k.color,
                                                      "highlight": {"background": k.color, "border": ACCENT}},
              "title": qname(base_graph(), k.iri)} for k in KINDS]
    edges, seen = [], Counter()
    for kind, p in links():
        pair = (kind.key, p.target.key)
        nth = seen[pair]          # links between the same two classes curve apart so labels don't collide
        seen[pair] += 1
        edges.append({"from": kind.key, "to": p.target.key, "label": p.qname, "title": f"{p.qname}: {p.label}",
                      "font": {"size": 11, "color": MUTED, "strokeWidth": 4, "strokeColor": CANVAS,
                               "align": "horizontal"},
                      "smooth": {"type": "curvedCW" if nth % 2 == 0 else "curvedCCW", "roundness": 0.12 + 0.18 * nth},
                      "selfReference": {"size": 34, "angle": 0.8}, "width": 1.2})
    options = _options(len(nodes), spacing=230)
    options["physics"]["forceAtlas2Based"].update(gravitationalConstant=-160, avoidOverlap=1)
    options["nodes"]["font"]["size"] = 14
    return _page(nodes, edges, options, height)
