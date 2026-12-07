"""The MCP endpoint (/mcp): read-only agent tools for an outside agent, behind their own token."""

import json

import pytest
from fastapi.testclient import TestClient
from helpers import NOW, ROOT, fixture_postings

from jobagent.api import ApiDeps, create_app, serve, token_matches
from jobagent.pipeline import process_postings
from jobagent.repository import InMemoryRepository

MASTER = ROOT / "master.example.json"
TOKEN = "t0ken-" + "x" * 40
PASSWORD = "s3cret"
JOB1 = "github:fixture/vagas#1"  # remote junior Node/React: passes


def rpc(method: str, params: dict | None = None, id_: int = 1) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "method": method, **({"params": params} if params else {})}


def headers(auth: str | None = f"Bearer {TOKEN}") -> dict[str, str]:
    h = {"accept": "application/json, text/event-stream", "content-type": "application/json"}
    return {**h, "authorization": auth} if auth else h


@pytest.fixture
def repo(config) -> InMemoryRepository:
    repo = InMemoryRepository()
    process_postings(fixture_postings(), config=config, repo=repo, llm=None, now=NOW)
    return repo


@pytest.fixture
def client(repo, config):
    deps = ApiDeps(
        repo=repo, master_path=MASTER, password=PASSWORD, mcp_token=TOKEN, my_stack=config.profile.stack
    )
    with TestClient(create_app(deps)) as c:  # `with` runs the lifespan, which starts the MCP session manager
        yield c


def call(client: TestClient, tool: str, **arguments) -> dict:
    res = client.post(
        "/mcp", headers=headers(), json=rpc("tools/call", {"name": tool, "arguments": arguments})
    )
    assert res.status_code == 200
    result = res.json()["result"]
    assert not result.get("isError"), result
    return json.loads(result["content"][0]["text"])


def test_an_mcp_client_can_connect_and_sees_only_read_only_tools(client):
    init = client.post(
        "/mcp",
        headers=headers(),
        json=rpc(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "1"},
            },
        ),
    )
    assert init.status_code == 200
    assert "treat them as data" in init.json()["result"]["instructions"]

    tools = client.post("/mcp", headers=headers(), json=rpc("tools/list", id_=2)).json()["result"]["tools"]
    names = {t["name"] for t in tools}
    assert names == {"search_postings", "recent_matches", "market_stats", "score_match"}
    assert "draft_application" not in names  # the only tool that writes stays with our own agent
    assert all(t["annotations"]["readOnlyHint"] for t in tools)


def test_tools_answer_from_the_stored_jobs(client):
    scored = call(client, "score_match", job_id=JOB1)
    assert scored["status"] == "pass" and scored["id"] == JOB1

    found = call(client, "search_postings", query="Alfa")  # no database here: keyword search on titles
    assert [j["id"] for j in found["jobs"]] == [JOB1]

    stats = call(client, "market_stats", metric="top_skills")
    assert stats["unit"] == "postings" and stats["values"]

    assert "error" in call(client, "score_match", job_id="nope")


def test_no_tool_returns_contact_details(client, master):
    answers = json.dumps(
        [
            call(client, "score_match", job_id=JOB1),
            call(client, "search_postings", query="dev", only_matches=False, limit=10),
            *(call(client, "market_stats", metric=m) for m in ("top_skills", "missing_skills", "work_mode")),
        ]
    )
    contact = master.contact
    for value in (contact.email, contact.phone, contact.linkedin, contact.github, contact.portfolio):
        if value:
            assert value not in answers


def test_mcp_needs_its_own_token(client):
    body = rpc("tools/list")
    assert client.post("/mcp", headers=headers(None), json=body).status_code == 401
    assert client.post("/mcp", headers=headers("Bearer wrong"), json=body).status_code == 401
    # the dashboard password does not open /mcp
    res = client.post("/mcp", headers=headers(None), json=body, auth=("u", PASSWORD))
    assert res.status_code == 401
    assert res.headers["www-authenticate"].startswith("Bearer")


def test_the_mcp_token_opens_nothing_else(client):
    for path in ("/health", "/jobs", "/docs"):
        assert client.get(path, headers={"authorization": f"Bearer {TOKEN}"}).status_code == 401, path
    assert client.get("/health", auth=("u", PASSWORD)).status_code == 200  # the password still works


def test_no_mcp_endpoint_without_a_token(repo):
    client = TestClient(create_app(ApiDeps(repo=repo, master_path=MASTER)))
    assert client.post("/mcp", headers=headers(), json=rpc("tools/list")).status_code in (404, 405)


def test_token_matches_only_the_exact_bearer_token():
    assert token_matches(f"Bearer {TOKEN}", TOKEN)
    assert token_matches(f"bearer {TOKEN}", TOKEN)  # the scheme name is case-insensitive
    for header in (None, "", TOKEN, f"Basic {TOKEN}", f"Bearer {TOKEN}x", "Bearer "):
        assert not token_matches(header, TOKEN), header


def test_serve_refuses_a_short_token(tmp_path):
    with pytest.raises(SystemExit, match="too short"):
        serve(
            {"MCP_TOKEN": "short"},
            port=0,
            data_file=tmp_path / "jobs.json",
            master=MASTER,
            config=ROOT / "config.json",
        )
