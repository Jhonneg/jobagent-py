"""Small text helpers shared by every module."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

_COMBINING_MARKS = re.compile(r"[̀-ͯ]")


def norm(value: Any) -> str:
    """Lowercase, strip accents, collapse whitespace. Used for every comparison."""
    text = "" if value is None else str(value)
    text = _COMBINING_MARKS.sub("", unicodedata.normalize("NFD", text)).lower()
    return re.sub(r"\s+", " ", text).strip()


STACK_ALIASES: dict[str, str] = {
    "node": "node.js", "nodejs": "node.js", "node js": "node.js",
    "next": "next.js", "nextjs": "next.js", "next js": "next.js",
    "reactjs": "react", "react.js": "react",
    "ts": "typescript", "js": "javascript",
    "postgres": "postgresql", "psql": "postgresql",
    "mongo": "mongodb", "tailwindcss": "tailwind", "tailwind css": "tailwind",
    "github-actions": "github actions", "actions": "github actions",
    "socketio": "socket.io", "rest api": "rest", "restful": "rest", "api rest": "rest",
    "html5": "html", "css3": "css",
    "aws ec2": "aws", "openai api": "openai",
}  # fmt: skip


def norm_stack(value: Any) -> str:
    """Normalise a technology name so "NodeJS", "node" and "Node.js" compare equal."""
    n = norm(value)
    return STACK_ALIASES.get(n, n)


def escape_html(value: Any) -> str:
    text = "" if value is None else str(value)
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )


_ENTITIES = {"&lt;": "<", "&gt;": ">", "&quot;": '"', "&#39;": "'", "&nbsp;": " ", "&amp;": "&"}
_ENTITY_RE = re.compile(r"&(?:lt|gt|quot|#39|nbsp|amp);")


def _decode(text: str) -> str:
    return _ENTITY_RE.sub(lambda m: _ENTITIES[m.group(0)], text)


def strip_html(value: Any) -> str:
    """Board APIs return HTML, sometimes entity-escaped (Greenhouse). Decode, drop tags, decode again."""
    once = _decode("" if value is None else str(value))
    spaced = re.sub(r"<(?:br|/p|/li|/h\d)\s*/?>", "\n", once, flags=re.IGNORECASE)
    text = _decode(re.sub(r"<[^>]+>", " ", spaced))
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()
