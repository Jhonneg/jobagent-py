"""Read and validate the JSON files you edit by hand. A typo fails loudly here, not deep in a run."""

from __future__ import annotations

from pathlib import Path

from .models import Config, Master, Watchlist


def load_config(path: Path | str) -> Config:
    return Config.model_validate_json(Path(path).read_text(encoding="utf-8"))


def load_master(path: Path | str) -> Master:
    return Master.model_validate_json(Path(path).read_text(encoding="utf-8"))


def load_watchlist(path: Path | str) -> Watchlist:
    return Watchlist.model_validate_json(Path(path).read_text(encoding="utf-8"))
