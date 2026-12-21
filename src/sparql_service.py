# src/sparql_service.py
"""Parse, classify, guard and run SPARQL against an in-memory rdflib Graph.

Queries are classified with rdflib's own SPARQL parser (not by their first
word), so PREFIX lines, comments, ASK and DESCRIBE all work. Operations that
read files or URLs on the server (LOAD, SERVICE, FROM, USING) or wipe whole
graphs (CLEAR, DROP, ...) are rejected before anything runs.
"""
from dataclasses import dataclass, field

import rdflib.plugins.sparql as rdflib_sparql
from pyparsing import ParseException, ParseResults
from rdflib import BNode, Graph, Literal, URIRef
from rdflib.plugins.sparql.parser import parseQuery, parseUpdate
from rdflib.plugins.sparql.parserutils import CompValue

# Never let FROM / FROM NAMED / USING fetch documents from disk or the network.
rdflib_sparql.SPARQL_LOAD_GRAPHS = False

READ_KINDS = {"SelectQuery": "SELECT", "AskQuery": "ASK",
              "ConstructQuery": "CONSTRUCT", "DescribeQuery": "DESCRIBE"}

ALLOWED_UPDATES = {"InsertData": "INSERT DATA", "DeleteData": "DELETE DATA",
                   "DeleteWhere": "DELETE WHERE", "Modify": "INSERT/DELETE … WHERE"}

BLOCKED_UPDATES = {"Load": "LOAD", "Clear": "CLEAR", "Drop": "DROP", "Create": "CREATE",
                   "Add": "ADD", "Move": "MOVE", "Copy": "COPY"}

BLOCKED_PATTERNS = {"ServiceGraphPattern": "SERVICE (federated queries)",
                    "DatasetClause": "FROM / FROM NAMED",
                    "UsingClause": "USING"}


class QueryError(ValueError):
    """A query that can't be run. The message is safe to show to users."""


@dataclass
class ParsedQuery:
    text: str
    kind: str                                   # SELECT, ASK, CONSTRUCT, DESCRIBE or UPDATE
    operations: list[str] = field(default_factory=list)   # readable names of update operations
    destructive: bool = False                   # removes triples -> ask the user to confirm

    @property
    def is_update(self) -> bool:
        return self.kind == "UPDATE"


@dataclass
class QueryResult:
    kind: str
    columns: list[str] = field(default_factory=list)
    rows: list[dict] = field(default_factory=list)
    boolean: bool | None = None                 # ASK
    graph: Graph | None = None                  # CONSTRUCT / DESCRIBE
    added: int = 0                              # UPDATE
    removed: int = 0                            # UPDATE


def _nodes(tree):
    """Yield every CompValue in a parse tree."""
    if isinstance(tree, CompValue):
        yield tree
        for value in tree.values():
            yield from _nodes(value)
    elif isinstance(tree, (list, tuple, ParseResults)):
        for value in tree:
            yield from _nodes(value)


def _reject_blocked_patterns(tree) -> None:
    for node in _nodes(tree):
        if node.name in BLOCKED_PATTERNS:
            raise QueryError(f"{BLOCKED_PATTERNS[node.name]} is disabled in this demo: "
                             "it can make the server read files or URLs.")


def _syntax_message(err: ParseException) -> str:
    return f"SPARQL syntax error at line {err.lineno}, column {err.col}: {err.msg}"


def parse(query: str) -> ParsedQuery:
    """Classify a query and check it's allowed. Raises QueryError otherwise."""
    text = (query or "").strip()
    if not text:
        raise QueryError("The query is empty.")

    try:
        tree = parseQuery(text)
    except ParseException as query_err:
        try:
            update = parseUpdate(text)
        except ParseException as update_err:
            # Report the error from whichever grammar got further into the text.
            best = update_err if update_err.loc > query_err.loc else query_err
            raise QueryError(_syntax_message(best)) from None
    else:
        _reject_blocked_patterns(tree)
        return ParsedQuery(text=text, kind=READ_KINDS[tree[1].name])

    ops = list(update.request or [])
    if not ops:
        raise QueryError("The update contains no operations.")
    for op in ops:
        if op.name in BLOCKED_UPDATES:
            raise QueryError(f"{BLOCKED_UPDATES[op.name]} is disabled in this demo.")
        if op.name not in ALLOWED_UPDATES:
            raise QueryError(f"Unsupported update operation: {op.name}.")
    _reject_blocked_patterns(update)

    destructive = any(op.name in ("DeleteData", "DeleteWhere") or
                      (op.name == "Modify" and "delete" in op) for op in ops)
    return ParsedQuery(text=text, kind="UPDATE",
                       operations=[_operation_label(op) for op in ops],
                       destructive=destructive)


def _operation_label(op: CompValue) -> str:
    if op.name != "Modify":
        return ALLOWED_UPDATES[op.name]
    parts = [word for word in ("delete", "insert") if word in op]
    return "/".join(p.upper() for p in parts) + " … WHERE"


def _display(term, graph: Graph):
    """Readable cell value: ex:Person1 instead of a full URI, numbers stay numbers."""
    if term is None:
        return None
    if isinstance(term, URIRef):
        short = graph.namespace_manager.normalizeUri(term)
        return short if not short.startswith("<") else str(term)
    if isinstance(term, BNode):
        return f"_:{term}"
    if isinstance(term, Literal):
        value = term.toPython()
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return value
        return str(term)
    return str(term)


def _uniform_columns(rows: list[dict], columns: list[str]) -> None:
    """Make each column one type (numbers or text) so the table renders cleanly."""
    for col in columns:
        values = [r[col] for r in rows if r.get(col) is not None]
        if any(not isinstance(v, (int, float)) for v in values):
            for r in rows:
                if r.get(col) is not None:
                    r[col] = str(r[col])


def _triples_table(g: Graph, source: Graph) -> tuple[list[str], list[dict]]:
    cols = ["subject", "predicate", "object"]
    rows = [{"subject": _display(s, source), "predicate": _display(p, source),
             "object": _display(o, source)} for s, p, o in sorted(g)]
    _uniform_columns(rows, cols)
    return cols, rows


def execute(graph: Graph, query: str | ParsedQuery) -> QueryResult:
    """Run an allowed query. Raises QueryError with a readable message on failure."""
    parsed = query if isinstance(query, ParsedQuery) else parse(query)

    try:
        if parsed.is_update:
            before = set(graph)
            graph.update(parsed.text)
            after = set(graph)
            return QueryResult(kind="UPDATE", added=len(after - before),
                               removed=len(before - after))

        result = graph.query(parsed.text)
    except QueryError:
        raise
    except Exception as err:  # rdflib raises many types (unknown prefix, bad literal...)
        raise QueryError(f"Query failed: {err}") from None

    if parsed.kind == "SELECT":
        columns = [str(v) for v in result.vars]
        rows = [{c: _display(row[i], graph) for i, c in enumerate(columns)} for row in result]
        _uniform_columns(rows, columns)
        return QueryResult(kind="SELECT", columns=columns, rows=rows)
    if parsed.kind == "ASK":
        return QueryResult(kind="ASK", boolean=bool(result.askAnswer))

    constructed = Graph(namespace_manager=graph.namespace_manager)
    for triple in result.graph:
        constructed.add(triple)
    columns, rows = _triples_table(constructed, graph)
    return QueryResult(kind=parsed.kind, columns=columns, rows=rows, graph=constructed)
