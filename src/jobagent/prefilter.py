"""Free, deterministic checks that run BEFORE the LLM, so obviously wrong postings cost nothing."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .models import Mode, Posting
from .text import norm

SENIOR_LABELS = {"senior", "pleno", "especialista", "lead", "staff", "principal"}
JUNIOR_LABELS = {"junior", "estagio", "trainee", "jovem aprendiz"}


@dataclass(frozen=True)
class LabelHints:
    has_junior: bool
    has_senior: bool
    stale: bool
    mode: Mode | None


def norm_label(label: str) -> str:
    """'👴 Senior' -> 'senior': some repos (react-brasil/vagas) put emojis or symbols in front of labels."""
    return re.sub(r"^[^a-z0-9]+", "", norm(label))


def label_hints(labels: list[str]) -> LabelHints:
    normalised = {norm_label(label) for label in labels}
    mode: Mode | None = None
    if "remoto" in normalised:
        mode = "remote"
    elif "hibrido" in normalised:
        mode = "hybrid"
    elif "presencial" in normalised:
        mode = "onsite"
    return LabelHints(
        has_junior=bool(normalised & JUNIOR_LABELS),
        has_senior=bool(normalised & SENIOR_LABELS),
        stale="stale" in normalised,
        mode=mode,
    )


@dataclass(frozen=True)
class TitleTag:
    mode: Mode | None = None
    city_candidates: list[str] = field(default_factory=list)


def title_tag(title: str) -> TitleTag:
    """'[Híbrido / São Paulo, Brasil] Role na Empresa' -> mode hybrid, city candidates ['São Paulo']."""
    match = re.match(r"^\s*\[([^\]]+)\]", title)
    if not match:
        return TitleTag()
    mode: Mode | None = None
    cities: list[str] = []
    for part in (p.strip() for p in re.split(r"[/|,;-]", match.group(1))):
        n = norm(part)
        if not n:
            continue
        if n in ("remoto", "remote"):
            mode = "remote"
        elif n in ("hibrido", "hybrid"):
            mode = "hybrid"
        elif n in ("presencial", "on-site", "onsite"):
            mode = "onsite"
        elif n not in ("brasil", "brazil") and len(n) > 2:
            cities.append(part)
    return TitleTag(mode, cities)


_DEV_TITLE = re.compile(
    r"(desenvolv|developer|programador|engenheir[oa] de software|software engineer|full ?-?stack"
    r"|back ?-?end|front ?-?end|\bdev\b|analista de sistemas|\bsistemas\b|\bsoftware\b)"
)
_SENIOR_TITLE = re.compile(
    r"\b(senior|sr|pleno|pl|lead|staff|principal|especialista|gerente|manager|coordenador|head"
    r"|arquiteto|architect|diretor|ii|iii|iv)\b"
)
_JUNIOR_TITLE = re.compile(r"\b(junior|jr|estagio|estagiario|trainee|intern|internship)\b")


# Trainee programs often name only the area ("Trainee de Tecnologia", "Tech Trainee"), not the role.
# A bare "trainee" is not enough: "Trainee Comercial" is a sales program.
_TRAINEE = re.compile(r"\btrainee\b")
_TECH_AREA = re.compile(r"\b(tecnologia|technology|tech|ti|it|dados|data|ia|ai|engenharia de software)\b")


def is_dev_title(title: str) -> bool:
    """Company boards list every job; titles that are clearly not software roles are skipped."""
    t = norm(title)
    if _DEV_TITLE.search(t):
        return True
    return bool(_TRAINEE.search(t) and _TECH_AREA.search(t))


def is_senior_title(title: str) -> bool:
    t = norm(title)
    return bool(_SENIOR_TITLE.search(t)) and not _JUNIOR_TITLE.search(t)


def prefilter(posting: Posting) -> str | None:
    """Return a rejection reason, or None to continue to the LLM."""
    hints = label_hints(posting.labels)
    if hints.stale:
        return "marcada como antiga pelos mantenedores do repositório"
    if hints.has_senior and not hints.has_junior:
        return "etiqueta sênior/pleno e não júnior"
    if is_senior_title(posting.title):
        return "o cargo diz sênior/pleno/lead"
    return None
