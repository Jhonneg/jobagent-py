import pytest
from helpers import NOW, POSTED, ex, posting

from jobagent.extract import build_prompt, extract, heuristic_extract, normalize_extraction, parse_json
from jobagent.filter import evaluate, lookup_commute
from jobagent.models import Posting


def test_llm_reply_parsing_tolerates_fences_and_coerces_junk():
    assert parse_json('```json\n{"a":1}\n```') == {"a": 1}
    with pytest.raises(ValueError):
        parse_json("no json here")
    n = normalize_extraction(
        {
            "mode": "weird",
            "yearsRequired": "abc",
            "stack": ["NodeJS", "nodejs", 7],
            "seniority": "god",
            "contract": 5,
        }
    )
    assert n.mode == "unknown"
    assert n.years_required is None
    assert n.stack == ["node.js", "7"]
    assert n.seniority == "unknown"
    assert n.contract == "unknown"
    assert normalize_extraction({"yearsRequired": None}).years_required is None
    assert normalize_extraction({"yearsRequired": 0}).years_required == 0


def test_board_metadata_beats_the_llm_guess_and_reaches_the_prompt():
    p = Posting(
        id="x", source="s", url="https://e.com", title="Dev", body="b", company="Acme",
        location="Diadema, SP", workplace="hybrid", posted_at=POSTED,
    )  # fmt: skip
    assert "Board location: Diadema, SP" in build_prompt(p)
    assert "Board workplace type: hybrid" in build_prompt(p)
    reply = '{"isDeveloperRole":true,"mode":"remote","company":"Wrong","seniority":"junior","stack":["Node"]}'
    result = extract(p, lambda _system, _user: reply)
    assert result.mode == "hybrid"
    assert result.company == "Acme"


def test_heuristic_extractor_reads_labels_title_tag_stack_and_years():
    p = posting(
        title="[Híbrido / Diadema] Dev Node.js", body="Precisamos de 3 anos com Node.js e PostgreSQL. Graduação.",
        labels=["Júnior", "CLT"],
    )  # fmt: skip
    r = heuristic_extract(p)
    assert (r.mode, r.city, r.seniority, r.years_required, r.contract) == (
        "hybrid",
        "Diadema",
        "junior",
        3,
        "CLT",
    )
    assert {"node.js", "postgresql"} <= set(r.stack)
    assert r.degree_required is True


def test_commute_lookup_matches_longest_key_accent_insensitive(config):
    table = config.profile.commute_minutes_from_home
    assert lookup_commute("São Bernardo do Campo", table) == 45
    assert lookup_commute("Santo André - SP", table) == 55
    assert lookup_commute("Joinville", table) is None


def test_evaluate_pass_borderline_and_each_hard_reject(config):
    def run(**o):
        return evaluate(posting(), ex(**o), config, NOW)

    assert run(mode="remote", city=None).status == "pass"
    sp = run(city="São Paulo")
    assert sp.status == "pass"
    assert any("no limite" in f for f in sp.flags)
    assert run(city="Mauá").status == "pass"  # 75 <= 60 + 30
    assert "tabela de deslocamento" in run(city="Joinville").reasons[0]
    assert "nenhuma tecnologia em comum" in run(stack=["Java"]).reasons[0]
    assert "3+ anos" in run(yearsRequired=3).reasons[0]
    assert "senioridade: sênior" in run(seniority="senior").reasons[0]
    assert any("local incerto" in f for f in run(city=None).flags)
    assert run(stack=[]).status == "pass"  # an empty stack is not a reject


def test_score_favours_stack_fit_junior_level_and_freshness(config):
    fresh = evaluate(
        posting(posted_at=NOW.replace(hour=0)), ex(stack=["Node.js", "React"]), config, NOW
    ).score
    old = evaluate(
        posting(posted_at=NOW.replace(month=11, day=1)), ex(stack=["Node.js", "Java"]), config, NOW
    ).score
    assert fresh > old


def test_score_rounds_halves_up_like_v0(config):
    # 1 of 8 stack items match (7.5) + junior (25) + posted 5 days ago (8) = 40.5.
    # JavaScript's Math.round gives 41; Python's round() would give 40 (halves go to the even number).
    five_days_ago = NOW.replace(day=22)
    v = evaluate(
        posting(posted_at=five_days_ago),
        ex(stack=["Node.js", "Java", "PHP", "Ruby", "Go", "Vue", "C#", "Angular"]),
        config,
        NOW,
    )
    assert v.score == 41


def test_remote_jobs_restricted_to_another_region_are_rejected_brazil_latam_worldwide_pass(config):
    blocked = evaluate(posting(), ex(mode="remote", city=None, remoteRegion="US only"), config, NOW)
    assert "só para: US only" in blocked.reasons[0]
    for region in ("Brazil", "LATAM", "Worldwide", None):
        v = evaluate(posting(), ex(mode="remote", city=None, remoteRegion=region), config, NOW)
        assert v.status == "pass", region
