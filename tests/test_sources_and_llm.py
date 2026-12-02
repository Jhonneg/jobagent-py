from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

import pytest
from helpers import FakeHttp, ok_json

from jobagent.http import HttpResponse
from jobagent.llm import make_llm
from jobagent.models import Company
from jobagent.sources.boards import fetch_board, probe_slug
from jobagent.sources.github import SourceError, fetch_issues
from jobagent.sources.gupy import fetch_gupy, to_gupy_posting


def test_fetch_issues_paginates_skips_pull_requests_sends_token():
    page1 = [
        {"number": i + 1, "html_url": "u", "title": "t", "labels": [], "created_at": "d", **({"pull_request": {}} if i == 0 else {})}
        for i in range(100)
    ]  # fmt: skip

    def handler(call):
        page = parse_qs(urlparse(call.url).query)["page"][0]
        last = [{"number": 999, "html_url": "u", "title": "t", "labels": ["x"], "created_at": "d"}]
        return HttpResponse(200, data=page1 if page == "1" else last)

    http = FakeHttp(handler)
    out = fetch_issues("a/b", http, labels=["Júnior"], max_pages=3, token="tok")
    assert len(http.calls) == 2
    assert len(out) == 100  # 99 issues from page 1 + 1 from page 2
    assert http.calls[0].headers["authorization"] == "Bearer tok"
    assert "labels=J%C3%BAnior" in http.calls[0].url

    with pytest.raises(SourceError, match="HTTP 403"):
        fetch_issues("a/b", FakeHttp(lambda _c: HttpResponse(403)))


def test_llm_mock_returns_none_missing_key_raises_anthropic_parses_text_blocks():
    assert make_llm({"LLM_PROVIDER": "mock"}) is None
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        make_llm({"LLM_PROVIDER": "anthropic"})
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        make_llm({"LLM_PROVIDER": "openai"})

    http = ok_json({"content": [{"text": '{"a"'}, {"text": ":1}"}]})
    llm = make_llm({"ANTHROPIC_API_KEY": "k"}, http)
    assert llm is not None
    assert llm("sys", "usr") == '{"a":1}'
    assert http.calls[0].body["system"] == "sys"
    assert http.calls[0].headers["x-api-key"] == "k"

    openai = make_llm(
        {"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "k"},
        ok_json({"choices": [{"message": {"content": "hi"}}]}),
    )
    assert openai is not None
    assert openai("s", "u") == "hi"

    # JSON mode only when asked for (extraction). The cover note is prose: OpenAI rejects JSON mode with
    # HTTP 400 when no message mentions JSON, so `prepare` broke when it was always on.
    for json_mode in (True, False):
        http = ok_json({"choices": [{"message": {"content": "x"}}]})
        llm = make_llm({"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "k"}, http, json_mode=json_mode)
        assert llm is not None
        llm("s", "u")
        assert ("response_format" in http.calls[0].body) is json_mode

    failing = make_llm({"ANTHROPIC_API_KEY": "k"}, FakeHttp(lambda _c: HttpResponse(429, text="slow down")))
    assert failing is not None
    with pytest.raises(RuntimeError, match="HTTP 429"):
        failing("s", "u")


def test_greenhouse_adapter_maps_fields_decodes_content_drops_non_https_urls():
    jobs = [
        {"id": 11, "title": "Dev Júnior", "absolute_url": "https://boards.greenhouse.io/acme/jobs/11",
         "location": {"name": "São Paulo, Brazil"}, "updated_at": "2026-11-20T10:00:00-03:00",
         "content": "&lt;p&gt;Node.js &amp;amp; React&lt;/p&gt;"},
        {"id": 12, "title": "Bad", "absolute_url": "javascript:alert(1)", "location": {"name": "x"}},
    ]  # fmt: skip
    http = ok_json({"jobs": jobs})
    out = fetch_board(Company(platform="greenhouse", slug="acme", name="Acme"), http)
    assert "boards-api.greenhouse.io/v1/boards/acme/jobs?content=true" in http.calls[0].url
    assert len(out) == 1
    assert out[0].id == "greenhouse:acme#11"
    assert out[0].company == "Acme"
    assert out[0].location == "São Paulo, Brazil"
    assert "Node.js & React" in out[0].body
    assert out[0].posted_at == datetime(2026, 11, 20, 13, 0, tzinfo=UTC)


def test_lever_and_ashby_adapters_workplace_mapping_and_missing_dates():
    lever = fetch_board(
        Company(platform="lever", slug="x"),
        ok_json([
            {"id": "a1", "text": "Dev Jr", "hostedUrl": "https://jobs.lever.co/x/a1", "categories": {"location": "Remote - Brazil"},
             "workplaceType": "remote", "descriptionPlain": "desc", "lists": [{"text": "Requisitos", "content": "<li>Node</li>"}]},
            {"id": "a2", "text": "Dev", "hostedUrl": "https://jobs.lever.co/x/a2", "workplaceType": "unspecified"},
        ]),
    )  # fmt: skip
    assert lever[0].workplace == "remote"
    assert "Requisitos" in lever[0].body
    assert lever[0].posted_at is None
    assert lever[1].workplace is None
    assert lever[1].company == "x"  # no name -> slug

    ashby = fetch_board(
        Company(platform="ashby", slug="y", name="Why"),
        ok_json({"jobs": [
            {"title": "Backend Jr", "jobUrl": "https://jobs.ashbyhq.com/y/1", "workplaceType": "Hybrid", "location": "SP",
             "address": {"postalAddress": {"addressLocality": "São Paulo"}}, "descriptionPlain": "d", "publishedAt": "2026-11-25T00:00:00Z"},
        ]}),
    )  # fmt: skip
    assert ashby[0].workplace == "hybrid"
    assert ashby[0].location == "São Paulo"
    assert ashby[0].source == "ashby:y"


def test_fetch_board_errors_and_probe_distinguishes_not_found_from_network_down():
    with pytest.raises(SourceError, match="unknown platform"):
        fetch_board(Company(platform="workday", slug="x"), ok_json({}))
    with pytest.raises(SourceError, match="HTTP 404"):
        fetch_board(Company(platform="lever", slug="x"), FakeHttp(lambda _c: HttpResponse(404)))

    def handler(call):
        if "api.lever.co" in call.url:
            return HttpResponse(
                200, data=[{"id": "1", "text": "Dev", "hostedUrl": "https://jobs.lever.co/z/1"}]
            )
        return HttpResponse(404)

    hits, errors = probe_slug("z", FakeHttp(handler))
    assert [(h["platform"], h["count"]) for h in hits] == [("lever", 1)]
    assert errors == []  # 404s mean "not on this platform", not errors

    def down(_call):
        raise OSError("fetch failed")

    hits, errors = probe_slug("z", FakeHttp(down))
    assert hits == []
    assert len(errors) == 3  # a network failure must not look like "not found"


def test_gupy_field_mapping_and_pagination_stops_on_short_page():
    p = to_gupy_posting(
        {"id": 5, "name": "Dev Jr", "careerPageName": "Acme", "city": "Diadema", "state": "São Paulo",
         "workplaceType": "on-site", "jobUrl": "https://acme.gupy.io/job/x", "description": "<p>Node</p>",
         "publishedDate": "2026-11-26T00:00:00Z"}
    )  # fmt: skip
    assert (p.id, p.company, p.location, p.workplace, p.body) == (
        "gupy:5",
        "Acme",
        "Diadema, São Paulo",
        "onsite",
        "Node",
    )

    def handler(call):
        size = 10 if len(http.calls) == 1 else 3
        return HttpResponse(
            200,
            data={
                "data": [
                    {"id": i, "name": "Dev", "jobUrl": f"https://a.gupy.io/job/{i}"} for i in range(size)
                ]
            },
        )

    http = FakeHttp(handler)
    out = fetch_gupy(
        http,
        terms=["dev"],
        cities=["Diadema"],
        state="São Paulo",
        max_pages=3,
        delay_ms=0,
        sleep=lambda _s: None,
    )
    assert len(out) == 13
    assert len(http.calls) == 2  # the second page was short, so it stopped
    assert parse_qs(urlparse(http.calls[1].url).query)["offset"] == ["10"]
    assert parse_qs(urlparse(http.calls[0].url).query)["city"] == ["Diadema"]
