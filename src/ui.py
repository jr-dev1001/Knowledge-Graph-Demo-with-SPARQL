# src/ui.py
"""Small pieces of HTML shared by the pages. All text passed in is escaped."""
from html import escape
from pathlib import Path

import streamlit as st

from kg import KINDS, Kind

STYLES = Path(__file__).resolve().parent / "styles.css"
LOGO = Path(__file__).resolve().parent / "static" / "logo.svg"


def load_css() -> None:
    st.html(STYLES)


def glyph(kind: Kind) -> str:
    return f'<span class="kg-glyph kg-g-{kind.key}" aria-hidden="true"></span>'


def node(kind: Kind, text: str) -> str:
    return f'<span class="kg-node">{glyph(kind)}{escape(text)}</span>'


def hero(subject: tuple[Kind, str], predicate: str, obj: tuple[Kind, str], lede_html: str) -> str:
    return f"""<section class="kg-hero">
  <h1 class="kg-triple" aria-label="{escape(subject[1])} {escape(predicate)} {escape(obj[1])}">
    {node(*subject)}<span class="kg-edge"><i>{escape(predicate)}</i><b></b></span>{node(*obj)}
  </h1>
  <p class="kg-lede">{lede_html}</p>
</section>"""


def census(counts: dict[str, int], kinds=("employee", "project", "skill", "department", "office")) -> str:
    items = []
    for kind in KINDS:
        if kind.key in kinds:
            n = counts.get(kind.key, 0)
            items.append(f'<div>{glyph(kind)}<b>{n:,}</b><span>{kind.singular if n == 1 else kind.plural}</span></div>')
    return f'<div class="kg-census">{"".join(items)}</div>'


def legend(kinds) -> str:
    return '<div class="kg-legend">' + "".join(
        f"<span>{glyph(k)}{k.plural.capitalize()}</span>" for k in KINDS if k.key in kinds) + "</div>"


def page_header(title: str, text: str) -> None:
    st.html(f'<header class="kg-page"><h1>{escape(title)}</h1><p>{escape(text)}</p></header>')


def section(title: str, text: str = "") -> None:
    body = f"<p>{escape(text)}</p>" if text else ""
    st.html(f'<section class="kg-section"><h2>{escape(title)}</h2>{body}</section>')


def entity_header(kind: Kind, name: str, lines_html: list[str]) -> str:
    body = "".join(f"<p>{line}</p>" for line in lines_html if line)
    return (f'<div class="kg-entity"><div class="kg-entity-kind">{glyph(kind)}{escape(kind.singular.capitalize())}'
            f"</div><h2>{escape(name)}</h2>{body}</div>")


def footer(text: str) -> None:
    st.html(f'<footer class="kg-footer">{text}</footer>')
