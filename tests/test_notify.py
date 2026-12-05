"""Discord digest: which jobs, how they are written, and that untrusted posting text stays harmless."""

from helpers import FIXTURE_FILE, NOW, ROOT, FakeHttp, make_job

from jobagent.cli import main
from jobagent.http import HttpResponse
from jobagent.models import Verdict
from jobagent.notify import DISCORD_LIMIT, digest, job_line, new_matches, plain, send_discord

WEBHOOK = "https://discord.com/api/webhooks/1/secret"


def job(n: int, score: int = 80, **overrides):  # noqa: ANN001, ANN201
    fields = {"id": f"lever:x#{n}", "first_seen": NOW, "verdict": Verdict(status="pass", score=score)}
    return make_job(**{**fields, **overrides})


def test_new_matches_are_this_runs_passing_jobs_best_first():
    old = job(1)  # stored before the run started
    rejected = job(2, verdict=Verdict(status="reject", score=90))
    low, high = job(3, score=60), job(4, score=90)
    found = new_matches([old, rejected, low, high], known_before={"lever:x#1"})
    assert [j.id for j in found] == ["lever:x#4", "lever:x#3"]


def test_digest_lists_each_job_with_its_link():
    messages = digest([job(1, title="Desenvolvedor Júnior Node")], dashboard_url="https://x.onrender.com")
    assert len(messages) == 1
    text = messages[0]
    assert text.startswith("**1 vaga nova compatível** na busca de hoje · painel: <https://x.onrender.com>")
    assert "**80** Desenvolvedor Júnior Node · Acme · híbrido, Diadema" in text
    assert "<https://jobs.lever.co/x/1>" in text  # <...> stops Discord's preview card


def test_no_matches_means_no_message():
    assert digest([]) == []


def test_long_digests_are_split_under_discords_limit():
    jobs = [job(n, title=f"Desenvolvedor Backend Júnior número {n} " + "x" * 40) for n in range(60)]
    messages = digest(jobs)
    assert len(messages) > 1
    assert all(len(m) <= DISCORD_LIMIT for m in messages)
    assert sum(m.count("<https://") for m in messages) == 60  # no job lost at a split


def test_posting_text_cannot_ping_format_or_link():
    assert plain("@everyone **free** [click](https://evil.example)") == (
        "\\@everyone \\*\\*free\\*\\* \\[click\\](https: //evil.example)"
    )
    assert plain("line one\nline two") == "line one line two"
    assert len(plain("a" * 500)) == 90


def test_only_https_links_are_shown():
    assert "javascript" not in job_line(job(1, url="javascript:alert(1)"))
    assert "<http://" not in job_line(job(1, url="http://plain.example/job"))


def test_send_posts_each_message_with_mentions_disabled():
    http = FakeHttp(lambda _call: HttpResponse(204))
    send_discord(WEBHOOK, ["one", "two"], http)
    assert [c.body["content"] for c in http.calls] == ["one", "two"]
    assert all(c.body["allowed_mentions"] == {"parse": []} for c in http.calls)
    assert all(c.url == WEBHOOK for c in http.calls)


def run_with_notify(tmp_path, env, http):  # noqa: ANN001, ANN201
    args = ["--config", str(ROOT / "config.json"), "--data", str(tmp_path / "jobs.json"),
            "--watchlist", str(tmp_path / "none.json")]  # fmt: skip
    now = "2026-11-27T12:00:00Z"
    return main(["run", *args, "--fixture", str(FIXTURE_FILE), "--now", now, "--notify"], env=env, http=http)


def test_run_notify_sends_the_fixture_matches(tmp_path, capsys):
    http = FakeHttp(lambda _call: HttpResponse(204))
    assert run_with_notify(tmp_path, {"LLM_PROVIDER": "mock", "DISCORD_WEBHOOK_URL": WEBHOOK}, http) == 0
    assert len(http.calls) == 1
    assert http.calls[0].body["content"].startswith("**3 vagas novas compatíveis**")

    # a second run finds nothing new, so nothing is sent
    http.calls.clear()
    assert run_with_notify(tmp_path, {"LLM_PROVIDER": "mock", "DISCORD_WEBHOOK_URL": WEBHOOK}, http) == 0
    assert http.calls == []
    assert "nothing sent" in capsys.readouterr().err


def test_a_failed_send_does_not_fail_the_run(tmp_path, capsys):
    http = FakeHttp(lambda _call: HttpResponse(500, text="down"))
    assert run_with_notify(tmp_path, {"LLM_PROVIDER": "mock", "DISCORD_WEBHOOK_URL": WEBHOOK}, http) == 0
    assert "Could not send the Discord digest" in capsys.readouterr().err


def test_without_a_webhook_nothing_is_sent(tmp_path, capsys):
    http = FakeHttp(lambda _call: HttpResponse(204))
    assert run_with_notify(tmp_path, {"LLM_PROVIDER": "mock"}, http) == 0
    assert http.calls == []
    assert "DISCORD_WEBHOOK_URL is not set" in capsys.readouterr().err
