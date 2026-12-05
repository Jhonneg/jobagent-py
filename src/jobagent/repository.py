"""Where jobs are kept. The pipeline only knows the `Repository` interface (ports and adapters),
so storage can change (JSON file -> Postgres in pg_repository.py) without touching the domain code."""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Protocol

from .models import Job


class Repository(Protocol):
    last_run: datetime | None

    def has(self, job_id: str) -> bool: ...
    def ids(self) -> set[str]: ...  # every stored id at once: one query instead of one per posting
    def get(self, job_id: str) -> Job | None: ...
    def put(self, job: Job) -> None: ...
    def all(self) -> list[Job]: ...
    def save(self) -> None: ...  # make changes durable (a no-op where every put is already saved)


class InMemoryRepository:
    """Used by the tests, and for dry runs."""

    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self.last_run: datetime | None = None

    def has(self, job_id: str) -> bool:
        return job_id in self._jobs

    def ids(self) -> set[str]:
        return set(self._jobs)

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def put(self, job: Job) -> None:
        self._jobs[job.id] = job

    def all(self) -> list[Job]:
        return list(self._jobs.values())

    def save(self) -> None:
        """Nothing to write: everything lives in memory."""


class JsonFileRepository(InMemoryRepository):
    """A JSON file on disk. Call save() when you are done; it writes atomically, so a crash
    in the middle of a save cannot corrupt the file."""

    def __init__(self, path: Path) -> None:
        super().__init__()
        self.path = Path(path)
        if self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.last_run = datetime.fromisoformat(data["last_run"]) if data.get("last_run") else None
            for raw in data.get("jobs", {}).values():
                job = Job.model_validate(raw)
                self._jobs[job.id] = job

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "last_run": self.last_run.isoformat() if self.last_run else None,
            "jobs": {job_id: job.model_dump(mode="json") for job_id, job in self._jobs.items()},
        }
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)
