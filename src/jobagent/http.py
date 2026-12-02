"""A tiny HTTP layer, so everything that talks to the network can be tested with a fake.

Stage 1 uses only the standard library (urllib). When FastAPI arrives in stage 3 you can swap
`UrllibClient` for an httpx-based one without touching the adapters.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class HttpResponse:
    status: int
    data: Any = None  # parsed JSON, or None when the body was not JSON
    text: str = ""

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300


class HttpClient(Protocol):
    def get(self, url: str, headers: Mapping[str, str] | None = None) -> HttpResponse: ...
    def post(self, url: str, headers: Mapping[str, str], body: Mapping[str, Any]) -> HttpResponse: ...


class UrllibClient:
    """Real network client. HTTP errors (404, 403...) come back as a response; network failures raise."""

    def __init__(self, timeout: float = 15.0) -> None:
        self.timeout = timeout

    def get(self, url: str, headers: Mapping[str, str] | None = None) -> HttpResponse:
        return self._send(urllib.request.Request(url, headers=dict(headers or {}), method="GET"))

    def post(self, url: str, headers: Mapping[str, str], body: Mapping[str, Any]) -> HttpResponse:
        request = urllib.request.Request(
            url, data=json.dumps(body).encode(), headers=dict(headers), method="POST"
        )
        return self._send(request)

    def _send(self, request: urllib.request.Request) -> HttpResponse:
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as res:  # noqa: S310 - https only, see adapters
                return _to_response(res.status, res.read())
        except urllib.error.HTTPError as err:
            return _to_response(err.code, err.read())


def _to_response(status: int, raw: bytes) -> HttpResponse:
    text = raw.decode("utf-8", errors="replace")
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    return HttpResponse(status=status, data=data, text=text)
