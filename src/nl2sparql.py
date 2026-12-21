# src/nl2sparql.py
"""Turn a plain-English question into SPARQL with an OpenAI chat model.

Bring-your-own-key: the app passes in the key the user typed under API key.
OPENAI_API_KEY from a local .env file is only a fallback for local development.
The key is never logged, stored or included in error messages.
"""
import os
import re

import openai
from dotenv import load_dotenv

load_dotenv()  # local development only; does not override variables already set

DEFAULT_MODEL = "gpt-4o-mini"
MAX_QUESTION_CHARS = 300      # caps input cost per call
MAX_OUTPUT_TOKENS = 400       # caps output cost per call (a query is ~40-120 tokens)

SYSTEM_PROMPT = """You turn questions about Acme, a fictional software company, into ONE SPARQL 1.1 query
over its RDF knowledge graph.

These prefixes are already declared. Do NOT write PREFIX lines:
  ex: <http://example.org/>   foaf: <http://xmlns.com/foaf/0.1/>   org: <http://www.w3.org/ns/org#>
  rdf: rdfs: xsd: owl: (the standard W3C namespaces)

Schema (class, then each property, what it points to, and how many):
{schema}

Naming: every IRI is the kind of thing plus its name: ex:employee_..., ex:department_..., ex:office_...,
ex:project_..., ex:skill_..., ex:category_... . Never guess an IRI: match on names instead, e.g. ?s rdfs:label "Python" or
FILTER(CONTAINS(LCASE(?name), "priya")). Use the exact spelling from the lists of existing names above.

Rules:
- Questions -> SELECT (ASK for yes/no). Return readable names and labels, not only IRIs.
- Adding data -> INSERT DATA. Removing -> DELETE WHERE {{ ... }} or DELETE {{ ... }} WHERE {{ ... }}.
  Changing a value -> DELETE {{ ... }} INSERT {{ ... }} WHERE {{ ... }}.
- Never use LOAD, CLEAR, DROP, CREATE, ADD, MOVE, COPY, SERVICE, FROM or USING.
- Reply with the SPARQL query only: no explanation, no markdown fences.

Example: "Who in Lisbon knows React?"
SELECT ?name ?title WHERE {{
  ?person a ex:Employee ; foaf:name ?name ; ex:jobTitle ?title ;
          org:basedAt ?office ; ex:hasSkill ?skill .
  ?office ex:city "Lisbon" .
  ?skill rdfs:label "React" .
}}
ORDER BY ?name

Example: "Everyone in Melissa Reeves's organisation"
SELECT ?name ?title WHERE {{
  ?boss foaf:name "Melissa Reeves" .
  ?person org:reportsTo+ ?boss ; foaf:name ?name ; ex:jobTitle ?title .
}}
ORDER BY ?name"""


class NLError(Exception):
    """A problem to show the user. Messages never contain the API key."""


def resolve_api_key(user_key: str | None = None) -> str | None:
    """The key typed in the UI wins; otherwise fall back to OPENAI_API_KEY (local .env)."""
    key = (user_key or "").strip() or os.getenv("OPENAI_API_KEY", "").strip()
    return key or None


_FENCE = re.compile(r"```[\w-]*[ \t]*\n?(.*?)(?:```|\Z)", re.S)
_START = re.compile(r"^\s*(select|ask|construct|describe|insert|delete|with|prefix|base)\b", re.I)
_PROLOGUE = re.compile(r"^\s*(prefix|base)\b", re.I)


def extract_sparql(reply: str) -> str:
    """Pull the query out of a model reply.

    Handles code fences in any case (```sparql / ```SPARQL / ```), chatty text
    before the query, and PREFIX/BASE lines (dropped so the graph's own
    prefixes apply).
    """
    text = (reply or "").strip()
    fence = _FENCE.search(text)
    if fence:
        text = fence.group(1)
    lines = text.strip().splitlines()
    start = next((i for i, line in enumerate(lines) if _START.match(line)), 0)
    lines = [line for line in lines[start:] if not _PROLOGUE.match(line)]
    return "\n".join(lines).strip()


def build_messages(question: str, schema: str) -> list[dict]:
    """The exact messages sent to the model: instructions with the graph's schema, then the question."""
    return [{"role": "system", "content": SYSTEM_PROMPT.format(schema=schema)},
            {"role": "user", "content": question.strip()}]


def ask_model(question: str, api_key: str | None, *, schema: str = "", model: str | None = None,
              client=None) -> str:
    """Send the question to the model and return its raw reply. Raises NLError with a readable message."""
    question = (question or "").strip()
    if not question:
        raise NLError("Please type a question first.")
    if len(question) > MAX_QUESTION_CHARS:
        raise NLError(f"Please keep the question under {MAX_QUESTION_CHARS} characters.")
    if not api_key:
        raise NLError("Add your OpenAI API key under API key to use this feature.")

    model = model or os.getenv("OPENAI_MODEL", DEFAULT_MODEL)
    client = client or openai.OpenAI(api_key=api_key, timeout=30, max_retries=1)
    try:
        response = client.chat.completions.create(
            model=model,
            messages=build_messages(question, schema),
            temperature=0,
            max_completion_tokens=MAX_OUTPUT_TOKENS,
        )
    except openai.AuthenticationError:
        raise NLError("OpenAI rejected the API key. Check that it is correct and active.") from None
    except openai.RateLimitError:
        raise NLError("OpenAI rate limit or quota reached. Check the account's billing, "
                      "then try again.") from None
    except (openai.PermissionDeniedError, openai.NotFoundError):
        raise NLError(f"This API key can't use the model '{model}'.") from None
    except (openai.APITimeoutError, openai.APIConnectionError):
        raise NLError("Couldn't reach OpenAI. Check your internet connection and try again.") from None
    except openai.OpenAIError as err:
        raise NLError(f"OpenAI request failed ({type(err).__name__}). Please try again.") from None
    return (response.choices[0].message.content if response.choices else "") or ""


def nl_to_sparql(question: str, api_key: str | None, *, schema: str = "", model: str | None = None,
                 client=None) -> str:
    """Return a SPARQL query for the question. Raises NLError with a readable message."""
    sparql = extract_sparql(ask_model(question, api_key, schema=schema, model=model, client=client))
    if not sparql:
        raise NLError("The model returned an empty answer. Try rephrasing the question.")
    return sparql
