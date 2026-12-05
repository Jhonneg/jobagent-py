"""HTTP API tests: FastAPI's TestClient against in-memory storage and fakes (no network, no database)."""

import pytest
from fastapi.testclient import TestClient
from helpers import NOW, ROOT, MemoryVectors, fixture_postings, make_job

from jobagent.api import ApiDeps, create_app, filter_jobs
from jobagent.embeddings import FakeEmbedder, embed_jobs, embedding_text
from jobagent.loaders import load_master
from jobagent.pipeline import process_postings
from jobagent.repository import InMemoryRepository

MASTER = ROOT / "master.example.json"
JOB1 = "github:fixture/vagas#1"  # remote junior Node/React: passes
JOB1_URL = "/jobs/github:fixture/vagas%231"  # "#" must be sent as %23, the "/" can stay


@pytest.fixture
def repo(config) -> InMemoryRepository:
    repo = InMemoryRepository()
    process_postings(fixture_postings(), config=config, repo=repo, llm=None, now=NOW)
    return repo


@pytest.fixture
def client(repo) -> TestClient:
    return TestClient(create_app(ApiDeps(repo=repo, master_path=MASTER)))


@pytest.fixture
def search_client(repo) -> TestClient:
    vectors, embedder = MemoryVectors(), FakeEmbedder()
    embed_jobs(repo.all(), vectors, embedder, now=NOW)
    return TestClient(create_app(ApiDeps(repo=repo, master_path=MASTER, embedder=embedder, vectors=vectors)))


def test_health(client):
    body = client.get("/health").json()
    assert body == {
        "status": "ok",
        "storage": "memory",
        "jobs": 7,
        "last_run": "2026-11-27T12:00:00Z",
        "search": False,
    }


def test_list_shows_matches_best_first_with_paging(client):
    page = client.get("/jobs").json()
    assert page["total"] == 3
    scores = [j["score"] for j in page["items"]]
    assert scores == sorted(scores, reverse=True)
    assert "body" not in page["items"][0]  # summaries stay small

    second = client.get("/jobs", params={"limit": 1, "offset": 1}).json()
    assert (second["total"], len(second["items"]), second["items"][0]["id"]) == (3, 1, page["items"][1]["id"])


def test_list_says_when_each_job_was_found(client):
    items = client.get("/jobs", params={"status": "all"}).json()["items"]
    assert {j["first_seen"] for j in items} == {
        "2026-11-27T12:00:00Z"
    }  # the run's time, not the board's date


def test_list_sorts_by_score_or_by_date(client):
    def items(**params):  # noqa: ANN003, ANN202
        return client.get("/jobs", params={"status": "all", **params}).json()["items"]

    by_score = items()
    assert [j["score"] for j in by_score] == sorted((j["score"] for j in by_score), reverse=True)

    by_date = items(sort="date")
    dates = [j["posted_at"] for j in by_date]
    assert dates == sorted(dates, reverse=True)  # newest first
    assert {j["id"] for j in by_date} == {j["id"] for j in by_score}  # same jobs, other order
    assert client.get("/jobs", params={"sort": "oldest"}).status_code == 422


def test_list_filters(client):
    def ids(**params):  # noqa: ANN003, ANN202
        return {j["id"] for j in client.get("/jobs", params=params).json()["items"]}

    assert len(ids(status="all")) == 7
    assert "github:fixture/vagas#4" in ids(status="reject")  # Joinville
    assert ids(mode="remote") == {JOB1}
    assert ids(q="épsilon") == {"github:fixture/vagas#6"}  # title text, case-insensitive
    assert ids(min_score=100) == {JOB1}  # full stack fit + junior + fresh = 100
    assert ids(min_score=94) == {JOB1}  # the other two matches score 93


def test_bad_query_parameters_are_422(client):
    for params in ({"limit": 0}, {"limit": 500}, {"status": "maybe"}, {"min_score": -1}, {"mode": "space"}):
        assert client.get("/jobs", params=params).status_code == 422, params


def test_get_one_job_by_id_with_slash_and_hash(client):
    job = client.get(JOB1_URL).json()
    assert job["id"] == JOB1
    assert job["verdict"]["status"] == "pass"
    assert job["extracted"]["mode"] == "remote"
    assert client.get("/jobs/github:fixture/vagas%23999").status_code == 404


def test_change_state_persists_and_rejects_bad_input(client, repo):
    res = client.patch(f"{JOB1_URL}/state", json={"state": "saved"})
    assert res.status_code == 200
    assert res.json()["state"] == "saved"
    assert repo.get(JOB1).state == "saved"
    assert {j["id"] for j in client.get("/jobs", params={"state": "saved"}).json()["items"]} == {JOB1}

    assert (
        client.patch(f"{JOB1_URL}/state", json={"state": "applied"}).status_code == 422
    )  # not a state (yet)
    assert (
        client.patch(f"{JOB1_URL}/state", json={"state": "saved", "x": 1}).status_code == 422
    )  # unknown field
    assert client.patch("/jobs/nope/state", json={"state": "saved"}).status_code == 404


def test_prepare_drafts_and_stores_but_sends_nothing(client, repo):
    res = client.post(f"{JOB1_URL}/prepare")
    assert res.status_code == 200
    app = res.json()
    assert app["used_llm"] is False  # no LLM configured: the template note
    assert app["warnings"] == []
    assert load_master(MASTER).contact.name in app["cover"]
    assert repo.get(JOB1).application is not None
    assert client.post("/jobs/nope/prepare").status_code == 404


def test_prepare_with_an_llm_never_sends_contact_details_and_flags_invented_claims(repo):
    master = load_master(MASTER)
    prompts: list[str] = []

    def llm(system: str, user: str) -> str:
        prompts.append(system + user)
        return f"Tenho experiência com Java.\n{master.contact.name}"

    client = TestClient(create_app(ApiDeps(repo=repo, master_path=MASTER, llm=llm)))
    app = client.post(f"{JOB1_URL}/prepare").json()
    assert app["used_llm"] is True
    assert any('"java"' in w for w in app["warnings"])
    assert master.contact.email not in prompts[0]
    assert master.contact.phone not in prompts[0]


def test_cv_is_html_and_posting_text_cannot_inject_markup(client, repo):
    repo.put(
        make_job(id="evil#1", title='<script>alert("x")</script> Dev', body="<img src=x onerror=alert(1)>")
    )
    res = client.get("/jobs/evil%231/cv")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/html")
    assert "<!doctype html>" in res.text
    assert "<script" not in res.text
    assert "onerror" not in res.text


def test_search_needs_the_database_and_an_embedder(client):
    assert client.get("/search", params={"q": "node"}).status_code == 409


def test_search_orders_by_meaning_and_filters_by_status(search_client, repo):
    assert search_client.get("/health").json()["search"] is True
    hits = search_client.get("/search", params={"q": "java spring oracle", "limit": 3}).json()
    assert hits[0]["job"]["id"] == "github:fixture/vagas#5"  # the Java job
    assert hits[0]["similarity"] >= hits[-1]["similarity"]

    passed = search_client.get("/search", params={"q": "java spring oracle", "status": "pass"}).json()
    assert passed
    assert all(h["job"]["status"] == "pass" for h in passed)
    assert search_client.get("/search", params={"q": "x"}).status_code == 422  # too short


def test_stats(client):
    skills = client.get("/stats/skills", params={"limit": 3}).json()
    assert skills[0] == {"skill": "node.js", "count": 4}  # jobs 1, 2, 4 and 6
    market = client.get("/stats/market").json()
    assert (market["jobs"], market["read_by_llm"], market["matches"]) == (7, 6, 3)
    assert set(market["mode_share"]) <= {"remote", "hybrid", "onsite", "unknown"}
    assert sum(w["count"] for w in market["per_week"]) == 7


def test_cors_allows_only_the_local_dashboard(client):
    def preflight(origin: str):  # noqa: ANN202
        headers = {"Origin": origin, "Access-Control-Request-Method": "PATCH"}
        return client.options("/jobs", headers=headers).headers.get("access-control-allow-origin")

    assert preflight("http://localhost:5173") == "http://localhost:5173"
    assert preflight("https://evil.example") is None


def test_openapi_schema_lists_every_endpoint(client):
    paths = set(client.get("/openapi.json").json()["paths"])
    assert {"/health", "/jobs", "/jobs/{job_id}", "/jobs/{job_id}/state", "/jobs/{job_id}/prepare",
            "/jobs/{job_id}/cv", "/search", "/stats/skills", "/stats/market"} <= paths  # fmt: skip
    assert not any("run" in p for p in paths)  # collection stays in the CLI


def test_filter_jobs_is_a_plain_function():
    jobs = [make_job(id="a"), make_job(id="b", company="Zeta Ltda", extracted=None)]
    assert [j.id for j in filter_jobs(jobs, q="zeta")] == ["b"]
    assert filter_jobs(jobs, mode="remote") == []  # make_job's extraction is hybrid; b has none


@pytest.mark.integration
def test_api_on_postgres_with_search(pg_engine, config):
    from jobagent.pg_repository import PostgresRepository

    repo = PostgresRepository(pg_engine)
    process_postings(fixture_postings(), config=config, repo=repo, llm=None, now=NOW)
    embedder = FakeEmbedder()
    embed_jobs(repo.all(), repo, embedder, now=NOW)
    client = TestClient(create_app(ApiDeps(repo=repo, master_path=MASTER, embedder=embedder, vectors=repo)))

    assert client.get("/health").json()["storage"] == "postgres"
    assert client.get("/jobs").json()["total"] == 3
    assert client.patch(f"{JOB1_URL}/state", json={"state": "dismissed"}).json()["state"] == "dismissed"
    assert repo.get(JOB1).state == "dismissed"
    hits = client.get("/search", params={"q": "java spring oracle", "limit": 1}).json()
    assert hits[0]["job"]["id"] == "github:fixture/vagas#5"
    assert embedding_text(repo.get(JOB1))  # the stored job still has its text


def test_missing_skills_endpoint_leaves_out_his_stack(repo):
    from jobagent.loaders import load_config

    stack = load_config(ROOT / "config.json").profile.stack
    client = TestClient(create_app(ApiDeps(repo=repo, master_path=MASTER, my_stack=stack)))
    missing = {s["skill"]: s["count"] for s in client.get("/stats/missing-skills").json()}
    assert missing == {"java": 1}  # the fixture's other skills (node.js, react, ...) are all in his stack


def test_openapi_command_prints_the_schema_without_a_database(tmp_path, monkeypatch, capsys):
    import json

    from jobagent.cli import main

    monkeypatch.chdir(tmp_path)
    assert main(["openapi", "--master", str(MASTER)], env={}) == 0
    schema = json.loads(capsys.readouterr().out)
    assert "/stats/missing-skills" in schema["paths"]
    assert "JobSummary" in schema["components"]["schemas"]


# ---- stage 6: the API also serves the built dashboard ------------------------------------------------


@pytest.fixture
def dashboard_client(repo, tmp_path) -> TestClient:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>dashboard</html>")
    (dist / "assets" / "app.js").write_text("console.log('app')")
    (tmp_path / "secret.txt").write_text("outside dist")
    return TestClient(create_app(ApiDeps(repo=repo, master_path=MASTER, web_dist=dist)))


def test_dashboard_pages_and_assets_are_served(dashboard_client):
    assert dashboard_client.get("/").text == "<html>dashboard</html>"
    # a reload on a dashboard page gets index.html; React Router then picks the page
    for page in ("/stats", "/saved", "/job?id=github:fixture/vagas%231"):
        res = dashboard_client.get(page)
        assert res.status_code == 200 and res.text == "<html>dashboard</html>", page
    assert dashboard_client.get("/assets/app.js").text == "console.log('app')"


def test_api_routes_win_over_the_dashboard(dashboard_client):
    assert dashboard_client.get("/health").json()["status"] == "ok"
    assert dashboard_client.get("/jobs").json()["total"] == 3
    assert dashboard_client.get(JOB1_URL).json()["id"] == JOB1
    assert dashboard_client.get("/jobs/nope%231").status_code == 404  # still a JSON 404, not index.html
    assert dashboard_client.get("/openapi.json").json()["info"]["title"] == "job-agent API"
    # the catch-all route is not part of the API schema, so the generated TypeScript types do not change
    assert "/{path}" not in dashboard_client.get("/openapi.json").json()["paths"]


def test_dashboard_never_serves_files_outside_dist(dashboard_client):
    for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/assets/..%2f..%2fsecret.txt"):
        assert "outside dist" not in dashboard_client.get(path).text, path


def test_without_a_build_there_is_no_dashboard(client):
    assert client.get("/").status_code == 404


# ---- stage 7: one password (HTTP Basic auth) when hosted -------------------------------------------


@pytest.fixture
def locked_client(repo, tmp_path) -> TestClient:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>dashboard</html>")
    return TestClient(create_app(ApiDeps(repo=repo, master_path=MASTER, web_dist=dist, password="s3cret")))


def test_every_route_needs_the_password(locked_client):
    for method, path in [("get", "/health"), ("get", "/jobs"), ("get", "/"), ("get", "/stats"),
                         ("get", "/docs"), ("get", "/openapi.json"), ("post", f"{JOB1_URL}/prepare"),
                         ("post", "/chat")]:  # fmt: skip
        res = getattr(locked_client, method)(path)
        assert res.status_code == 401, path
        assert res.headers["www-authenticate"].startswith("Basic")  # makes the browser show its login box


def test_the_right_password_opens_api_and_dashboard(locked_client):
    auth = ("any-user", "s3cret")
    assert locked_client.get("/health", auth=auth).json()["status"] == "ok"
    assert locked_client.get("/stats", auth=auth).text == "<html>dashboard</html>"


def test_wrong_or_malformed_credentials_are_refused(locked_client):
    assert locked_client.get("/health", auth=("u", "S3CRET")).status_code == 401
    for header in (
        "Basic !!!not-base64",
        "Bearer s3cret",
        "Basic " + "czNjcmV0",
    ):  # last: "s3cret" without ":"
        assert locked_client.get("/health", headers={"authorization": header}).status_code == 401, header


def test_serve_refuses_a_network_address_without_a_password(tmp_path):
    from jobagent.api import serve

    kwargs = {
        "port": 8000,
        "data_file": tmp_path / "jobs.json",
        "master": MASTER,
        "config": ROOT / "config.json",
    }
    with pytest.raises(SystemExit, match="APP_PASSWORD"):
        serve({}, host="0.0.0.0", **kwargs)
