import json

from helpers import FIXTURE_FILE, ROOT

from jobagent.cli import load_dotenv, main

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
