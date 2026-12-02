import json

import pytest
from helpers import FIXTURE_FILE, NOW, ROOT, make_job, posting

from jobagent.cli import date_label, date_range, load_dotenv, main

NOW_ARG = "2026-11-27T12:00:00Z"


def base_args(tmp_path):
    return [
        "--config", str(ROOT / "config.json"), "--master", str(ROOT / "master.example.json"),
        "--watchlist", str(tmp_path / "none.json"), "--data", str(tmp_path / "jobs.json"),
    ]  # fmt: skip


def test_run_list_prepare_flow_offline(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)  # no stray .env
    env = {"LLM_PROVIDER": "mock"}
    args = base_args(tmp_path)

    assert main(["run", *args, "--fixture", str(FIXTURE_FILE), "--now", NOW_ARG], env=env) == 0
    stats = json.loads(capsys.readouterr().out)
    assert (stats["new"], stats["passed"], stats["rejected"]) == (7, 3, 4)

    assert main(["run", *args, "--fixture", str(FIXTURE_FILE), "--now", NOW_ARG], env=env) == 0
    again = json.loads(capsys.readouterr().out)
    assert (again["new"], again["seen"]) == (0, 7)

    assert main(["list", *args], env=env) == 0
    listing = capsys.readouterr().out
    assert "github:fixture/vagas#1" in listing
    assert "posted 2026-11-26" in listing  # every listed job shows its date
    assert "github:fixture/vagas#4" not in listing  # rejected, hidden by default
    assert main(["list", *args, "--status", "reject"], env=env) == 0
    assert "github:fixture/vagas#4" in capsys.readouterr().out

    out = tmp_path / "apps"
    assert main(["prepare", "github:fixture/vagas#1", *args, "--out", str(out)], env=env) == 0
    text = capsys.readouterr().out
    assert "Nothing was sent anywhere" in text
    assert "WARNING" not in text  # the template cover only says true things
    assert (out / "github_fixture_vagas_1.cover.txt").read_text(encoding="utf-8").strip()
    assert "<!doctype html>" in (out / "github_fixture_vagas_1.cv.html").read_text(encoding="utf-8")

    assert main(["prepare", "nope", *args, "--out", str(out)], env=env) == 1


def test_dotenv_reader_keeps_real_environment_variables(tmp_path):
    (tmp_path / ".env").write_text(
        "# comment\nLLM_PROVIDER=openai # inline\nOPENAI_API_KEY='k'\nEMPTY=\n", encoding="utf-8"
    )
    env = {"LLM_PROVIDER": "mock"}
    load_dotenv(tmp_path / ".env", env)
    assert env == {"LLM_PROVIDER": "mock", "OPENAI_API_KEY": "k"}


def test_dates_say_what_they_mean_posted_updated_or_first_seen():
    assert date_label(make_job(), NOW) == "posted 2026-11-26 (1d ago)"
    # yesterday evening is "1d ago", not "today", even if under 24 hours have passed
    assert date_label(make_job(posted_at=NOW.replace(day=26, hour=23)), NOW).endswith("(1d ago)")
    assert date_label(make_job(source="greenhouse:acme"), NOW).startswith("updated 2026-11-26")
    assert date_label(make_job(posted_at=NOW, first_seen=NOW), NOW) == "first seen 2026-11-27 (today)"
    assert date_range([posting(), posting(posted_at=NOW), posting(posted_at=None)]) == (
        "newest 2026-11-27, oldest 2026-11-26"
    )
    assert date_range([]) == "no dates"


def test_ctrl_c_during_a_run_saves_the_jobs_already_done(tmp_path, monkeypatch, capsys):
    import jobagent.cli as cli
    from jobagent.repository import JsonFileRepository

    def interrupted(_postings, *, repo, **_kwargs):
        repo.put(make_job())  # one job finished (and paid for) before Ctrl+C
        raise KeyboardInterrupt

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "process_postings", interrupted)
    args = base_args(tmp_path)
    assert main(["run", *args, "--fixture", str(FIXTURE_FILE)], env={"LLM_PROVIDER": "mock"}) == 130
    assert "Saved 1 new jobs" in capsys.readouterr().err
    assert JsonFileRepository(tmp_path / "jobs.json").has(make_job().id)


def test_stage2_commands_on_the_json_file_and_the_ones_that_need_the_database(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    env = {"LLM_PROVIDER": "mock"}
    args = base_args(tmp_path)
    assert main(["run", *args, "--fixture", str(FIXTURE_FILE), "--now", NOW_ARG], env=env) == 0
    capsys.readouterr()

    assert main(["analyze", *args], env=env) == 0
    report = capsys.readouterr().out
    assert "7 developer postings stored, 6 read by the LLM, 3 match your rules." in report
    assert "node.js" in report

    assert main(["reevaluate", *args, "--dry-run"], env=env) == 0
    assert "would change" in capsys.readouterr().out

    for command in (["import-json"], ["embed"], ["search", "node"]):
        assert main([*command, *args], env=env) == 1
        assert "DATABASE_URL" in capsys.readouterr().err


@pytest.mark.integration
def test_stage2_flow_on_postgres_import_list_reevaluate_embed_search(
    tmp_path, monkeypatch, capsys, pg_engine
):
    monkeypatch.chdir(tmp_path)
    args = base_args(tmp_path)
    json_env = {"LLM_PROVIDER": "mock"}
    assert main(["run", *args, "--fixture", str(FIXTURE_FILE), "--now", NOW_ARG], env=json_env) == 0

    db_env = {**json_env, "DATABASE_URL": pg_engine.url.render_as_string(hide_password=False),
              "EMBEDDING_PROVIDER": "fake"}  # fmt: skip
    assert main(["import-json", *args, "--from", str(tmp_path / "jobs.json")], env=db_env) == 0
    assert "Imported 7 jobs" in capsys.readouterr().out
    assert (
        main(["import-json", *args, "--from", str(tmp_path / "jobs.json")], env=db_env) == 0
    )  # twice is fine

    assert main(["list", *args], env=db_env) == 0
    assert "github:fixture/vagas#1" in capsys.readouterr().out

    assert main(["embed", *args], env=db_env) == 0
    assert "Embedded 6 jobs (0 unchanged" in capsys.readouterr().out
    assert main(["embed", *args], env=db_env) == 0
    assert "Embedded 0 jobs (6 unchanged" in capsys.readouterr().out

    assert main(["search", *args, "java spring oracle", "--limit", "1"], env=db_env) == 0
    assert "Desenvolvedor Java" in capsys.readouterr().out

    assert main(["reevaluate", *args], env=db_env) == 0
    assert "verdicts changed" in capsys.readouterr().out
