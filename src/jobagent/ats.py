"""ATS keyword matching: which of a posting's keywords the CV contains, in the posting's own words.

Applicant tracking systems (ATS) rank CVs by the words they share with the posting. This module:
1. finds the known keywords a posting asks for (KEYWORDS: one entry per idea, with the spellings people use),
2. remembers how the posting spells each one ("NodeJS", "APIs REST"), so the CV can use the same words,
3. checks which keywords his facts (master.json) back up,
4. reports each keyword as on the CV, in his facts but not on this CV, or not in his facts.

It never adds a skill he does not have: a keyword missing from his facts is only reported, as a gap.
Plain code, no LLM: the same posting always gives the same result, and every match can be explained.
"""

from __future__ import annotations

import html
import re
import unicodedata
from typing import Literal

from .models import KeywordHit, Master

# tech: a named technology ("Docker"). topic: a broader skill or practice ("API", "CI/CD", "IA"): it counts
# for the ATS, but the template cover note does not list it as a technology he works with.
Kind = Literal["tech", "topic", "soft", "language"]

# (name, kind, spellings). Spellings are regular expressions over lowercase text without accents
# ("comunicacao", not "comunicação"). Order matters only for display: the report follows the posting.
KEYWORDS: list[tuple[str, Kind, tuple[str, ...]]] = [
    # languages and frameworks
    ("Python", "tech", (r"python",)),
    ("JavaScript", "tech", (r"javascript", r"js")),
    ("TypeScript", "tech", (r"typescript",)),
    ("Node.js", "tech", (r"node(?:[\s.]?js)?",)),
    ("React", "tech", (r"react(?:\.?js)?(?![\s-]*native)",)),
    ("React Native", "tech", (r"react[\s-]*native",)),
    ("Next.js", "tech", (r"next[\s.]?js",)),
    ("Express", "tech", (r"express(?:\.?js)?",)),
    ("HTML", "tech", (r"html5?",)),
    ("CSS", "tech", (r"css3?",)),
    ("Tailwind CSS", "tech", (r"tailwind(?:\s?css)?",)),
    ("FastAPI", "tech", (r"fast\s?api",)),
    ("Pydantic", "tech", (r"pydantic",)),
    ("Django", "tech", (r"django",)),
    ("Flask", "tech", (r"flask",)),
    ("Java", "tech", (r"java",)),
    ("Spring", "tech", (r"spring(?:\s*boot)?",)),
    ("C#", "tech", (r"c#", r"c\s?sharp")),
    (".NET", "tech", (r"\.net(?:\s?core)?", r"dotnet", r"asp\.net")),
    ("PHP", "tech", (r"php",)),
    ("Laravel", "tech", (r"laravel",)),
    ("Ruby on Rails", "tech", (r"ruby", r"rails")),
    ("Go", "tech", (r"golang",)),
    ("Kotlin", "tech", (r"kotlin",)),
    ("Angular", "tech", (r"angular(?:js)?",)),
    ("Vue", "tech", (r"vue(?:\.?js)?",)),
    ("Socket.io", "tech", (r"socket\.?io",)),
    ("WebSockets", "tech", (r"web\s?sockets?",)),
    ("Streamlit", "tech", (r"streamlit",)),
    # APIs, architecture, practices
    ("REST", "topic", (r"restful", r"rest\s?(?:apis?|full)", r"apis?\s+rest(?:ful)?", r"rest")),
    ("API", "topic", (r"apis?",)),
    ("GraphQL", "tech", (r"graphql",)),
    ("Microsserviços", "topic", (r"micro-?s?servicos?", r"micro-?services?")),
    ("RabbitMQ", "tech", (r"rabbit\s?mq",)),
    ("Kafka", "tech", (r"kafka",)),
    (
        "Testes automatizados",
        "topic",
        (
            r"testes?\s+(?:automatizad|unitari|de\s+unidade|de\s+integracao)\w*",
            r"(?:unit|automated|integration)\s+tests?(?:ing)?",
            r"tdd",
        ),
    ),  # fmt: skip
    ("Jest", "tech", (r"jest",)),
    ("Pytest", "tech", (r"pytest",)),
    ("CI/CD", "topic", (r"ci\s?/\s?cd", r"integracao\s+continua", r"continuous\s+integration")),
    ("Git", "tech", (r"git",)),
    ("GitHub", "tech", (r"github",)),
    ("GitHub Actions", "tech", (r"github\s+actions",)),
    ("Agile", "topic", (r"agile", r"metodologias?\s+ageis", r"ageis", r"scrum", r"kanban")),
    ("SEO", "topic", (r"seo",)),
    # data and infrastructure
    ("SQL", "tech", (r"sql",)),
    ("PostgreSQL", "tech", (r"postgres(?:ql)?",)),
    ("MySQL", "tech", (r"mysql",)),
    ("MongoDB", "tech", (r"mongo(?:\s?db)?",)),
    ("Redis", "tech", (r"redis",)),
    ("Docker", "tech", (r"docker",)),
    ("Kubernetes", "tech", (r"kubernetes", r"k8s")),
    ("AWS", "tech", (r"aws", r"amazon\s+web\s+services")),
    ("Azure", "tech", (r"azure",)),
    ("GCP", "tech", (r"gcp", r"google\s+cloud")),
    ("Linux", "tech", (r"linux",)),
    ("Pandas", "tech", (r"pandas",)),
    ("Jupyter Notebook", "tech", (r"jupyter(?:\s+notebooks?)?",)),
    ("Power BI", "tech", (r"power\s?bi",)),
    ("Análise de dados", "topic", (r"analise\s+de\s+dados", r"data\s+analy(?:sis|tics)")),
    # AI
    ("IA", "topic", (r"ia", r"ai", r"inteligencia\s+artificial", r"artificial\s+intelligence")),
    ("IA generativa", "topic", (r"ia\s+generativa", r"generative\s+ai", r"gen\s?ai")),
    ("Agentes de IA", "topic", (r"agentes?\s+(?:de\s+)?(?:ia|ai)", r"ai\s+agents?", r"agentic")),
    ("LLM", "topic", (r"llms?", r"large\s+language\s+models?")),
    ("RAG", "topic", (r"rag", r"retrieval[\s-]augmented")),
    ("LangChain", "tech", (r"lang\s?chain",)),
    ("OpenAI", "tech", (r"openai",)),
    ("Embeddings", "topic", (r"embeddings?",)),
    ("pgvector", "tech", (r"pgvector",)),
    ("Pinecone", "tech", (r"pinecone",)),
    ("ChromaDB", "tech", (r"chroma(?:\s?db)?",)),
    ("MCP", "tech", (r"mcp", r"model\s+context\s+protocol")),
    ("Machine Learning", "topic", (r"machine\s+learning", r"aprendizado\s+de\s+maquina")),
    ("Automação", "topic", (r"automac(?:ao|oes)", r"automation", r"automatizar")),
    # spoken languages
    ("Inglês", "language", (r"ingles", r"english")),
    ("Espanhol", "language", (r"espanhol", r"spanish")),
    # soft skills
    ("Comunicação", "soft", (r"comunicac(?:ao|ativ\w*)", r"communication")),
    ("Trabalho em equipe", "soft", (r"trabalh\w*\s+em\s+equipe", r"team\s?work", r"team\s+player")),
    ("Proatividade", "soft", (r"pro-?ativ\w*", r"proactiv\w*")),
    ("Resolução de problemas", "soft", (r"resolu\w*\s+de\s+problemas", r"problem[\s-]solving")),
    (
        "Gerenciamento de tempo",
        "soft",
        (r"gest(?:ao|ionar)\s+(?:do\s+|de\s+)?tempo", r"gerenciamento\s+de\s+tempo", r"time\s+management"),
    ),  # fmt: skip
    ("Lógica de programação", "soft", (r"logica\s+de\s+programacao", r"programming\s+logic")),
    ("Autonomia", "soft", (r"autonomi\w*", r"autonomous\w*")),
    ("Pensamento analítico", "soft", (r"pensamento\s+analitico", r"analytical\s+(?:thinking|skills)")),
]

# Letters, digits and the symbols that are part of names (c#, c++) on both sides; a "." only before a
# match, so "js" in "node.js" is not JavaScript, but "API." at the end of a sentence still counts.
_COMPILED = [
    (name, kind, re.compile(r"(?<![a-z0-9.#+])(?:" + "|".join(spellings) + r")(?![a-z0-9#+])"))
    for name, kind, spellings in KEYWORDS
]
KIND = {name: kind for name, kind, _ in KEYWORDS}


def _fold(text: str) -> tuple[str, list[int]]:
    """Lowercase without accents, plus where each folded character came from in the original text.

    The map lets a match in the folded text be cut out of the original, accents and capitals included.
    """
    out: list[str] = []
    origin: list[int] = []
    for i, ch in enumerate(text):
        for f in unicodedata.normalize("NFD", ch).lower():
            if not unicodedata.combining(f):
                out.append(f)
                origin.append(i)
    return "".join(out), origin


def find(text: str) -> dict[str, str]:
    """Keywords in `text`, in order of first appearance: {keyword name: how the text spells it}.

    A spelling with a capital letter wins over an all-lowercase one ("NodeJS" over "nodejs"),
    since it is more likely the way the company writes the name. A lowercase spelling that is only our
    name in other case ("postgresql") is given our capitals: matching ignores case, readers do not.
    """
    folded, origin = _fold(text)
    found: list[tuple[int, str, str]] = []
    for name, _, rx in _COMPILED:
        spellings = [text[origin[m.start()] : origin[m.end() - 1] + 1] for m in rx.finditer(folded)]
        if spellings:
            first = next(m.start() for m in rx.finditer(folded))
            best = " ".join(next((s for s in spellings if s != s.lower()), spellings[0]).split())
            if best == best.lower() and best == name.lower():
                best = name  # "fastapi" (e.g. from the lowercase extracted stack) is just "FastAPI"
            found.append((first, name, best))
    return {name: spelling for _, name, spelling in sorted(found)}


def facts_text(master: Master) -> str:
    """Everything in master.json that states a fact about him (not his contact details)."""
    parts: list[str] = [*master.summaries.values()]
    for group, items in master.skills.items():
        parts += [group, *items]
    for p in master.projects:
        parts += [p.name, *p.tech, *p.bullets]
    for e in master.experience:
        parts += [e.role, *e.bullets]
    for ed in master.education:
        parts += [ed.course, ed.notes or ""]
    for lang in master.languages:
        parts += [lang.name, lang.level]
    return "\n".join(parts)


def respell(item: str, posting_terms: dict[str, str]) -> str:
    """Write one CV item ("Node.js") the way the posting does ("NodeJS"), when the item is nothing but
    that keyword. "AWS EC2" or "PostgreSQL (pgvector)" say more than the keyword, so they stay as written.
    """
    folded = _fold(item)[0].strip()
    name = next((n for n, _, rx in _COMPILED if n in posting_terms and rx.fullmatch(folded)), None)
    if name is None:
        return item
    term = posting_terms[name]
    if item[:1].isupper() and term[:1].islower():
        term = term[:1].upper() + term[1:]  # "proatividade" in a list that starts with capitals
    return term


def visible_text(page: str) -> str:
    """The words a reader (or an ATS) sees in an HTML page: tags removed, entities decoded."""
    page = re.sub(r"<(style|title)[^>]*>.*?</\1>", " ", page, flags=re.S)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", page)).split())


def report(posting_terms: dict[str, str], facts: set[str], cv_text: str) -> list[KeywordHit]:
    """For each keyword in the posting: on the CV, in his facts but not on this CV, or not in his facts."""
    on_cv = set(find(cv_text))
    hits: list[KeywordHit] = []
    for name, term in posting_terms.items():
        if name in on_cv:
            status: Literal["on_cv", "in_facts", "missing"] = "on_cv"
        elif name in facts:
            status = "in_facts"
        else:
            status = "missing"
        hits.append(KeywordHit(keyword=name, term=term, kind=KIND[name], status=status))
    return hits
