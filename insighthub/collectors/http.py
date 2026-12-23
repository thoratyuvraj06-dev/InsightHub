"""One polite web client shared by all collectors.

It limits download size, retries short outages, leaves a gap between requests to
hosts that ask for one, and respects robots.txt before reading an article page.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from concurrent.futures import Future
from urllib.robotparser import RobotFileParser

import httpx

from ..stopping import StopSign
from ..text import host_of

AGENT_TOKEN = "InsightHubAI"
USER_AGENT = f"Mozilla/5.0 (compatible; {AGENT_TOKEN}/1.0; personal feed reader)"

# Seconds to leave between two requests to the same host.
HOST_GAPS = {
    "api.gdeltproject.org": 6.0,  # GDELT asks for at most one request every 5 seconds
    "api.football-data.org": 6.5,  # free plan: 10 requests a minute
}
MAX_BYTES = 6_000_000
RETRY_STATUS = {429, 500, 502, 503, 504}


class Pacer:
    """Hands out time slots, so that requests to a slow host never come too close together."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._next_slot: dict[str, float] = {}

    def seconds_to_wait(self, host: str) -> float:
        gap = HOST_GAPS.get(host)
        if not gap:
            return 0.0
        with self._lock:
            now = time.monotonic()
            slot = max(now, self._next_slot.get(host, 0.0))
            self._next_slot[host] = slot + gap
        return slot - now


_SHARED_PACER = Pacer()  # a briefing and a question can run at the same time


class FetchError(Exception):
    """A source could not be read. The message is written for the person using the app."""


class RunCache:
    """Fetch each address once per run, even when several agents ask at the same time."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: dict[str, Future] = {}

    def get(self, key: str, make: Callable[[], object]) -> object:
        with self._lock:
            future = self._items.get(key)
            mine = future is None
            if mine:
                future = self._items[key] = Future()
        if mine:
            try:
                future.set_result(make())
            except Exception as error:  # handed on to everyone who asked
                future.set_exception(error)
        return future.result()


class Http:
    def __init__(
        self,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] | None = None,
        pacer: Pacer = _SHARED_PACER,
    ):
        self._client = httpx.Client(
            transport=transport,
            timeout=httpx.Timeout(25.0, connect=10.0),
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT, "Accept-Language": "en"},
        )
        self.stop = StopSign()  # replaced by the run's own stop sign
        self._sleep = sleep
        self._pacer = pacer
        self._robots = RunCache()
        self._failed_in_a_row: dict[str, int] = {}  # per host, for this run

    def close(self) -> None:
        self._client.close()

    def _wait(self, seconds: float) -> None:
        (self._sleep or self.stop.pause)(seconds)

    def get(self, url: str, *, params=None, headers: dict | None = None, retries: int = 2) -> httpx.Response:
        host = host_of(url)
        if self._failed_in_a_row.get(host, 0) >= 2:  # do not keep waiting for a host that is down
            raise FetchError(f"{host} is not working right now")
        problem = ""
        for attempt in range(retries + 1):
            self.stop.check()
            if (wait := self._pacer.seconds_to_wait(host)) > 0:
                self._wait(wait)
            pause = HOST_GAPS.get(host, 2.0) * (attempt + 1)
            try:
                response = self._download(url, params, headers)
            except httpx.HTTPError as error:
                problem = f"{host} did not answer ({type(error).__name__})"
                pause = 1.0
            else:
                if response.status_code < 400:
                    self._failed_in_a_row[host] = 0
                    return response
                problem = f"{host} answered with error {response.status_code}"
                if response.status_code not in RETRY_STATUS:
                    raise FetchError(problem)  # the host works, this one page does not
                asked = response.headers.get("retry-after", "")
                if asked.isdigit():
                    pause = min(float(asked), 30.0)
            if attempt < retries:
                self._wait(pause)
        self._failed_in_a_row[host] = self._failed_in_a_row.get(host, 0) + 1
        raise FetchError(problem)

    def may_read(self, url: str) -> bool:
        """Does the site's robots.txt allow this app to read the page?"""
        parts = httpx.URL(url)
        root = f"{parts.scheme}://{parts.netloc.decode()}"

        def load() -> RobotFileParser:
            rules = RobotFileParser()
            try:
                response = self._download(root + "/robots.txt", None, None)
            except httpx.HTTPError:
                rules.disallow_all = True
                return rules
            if response.status_code >= 500:
                rules.disallow_all = True
            elif response.status_code >= 400:
                rules.allow_all = True
            else:
                rules.parse(response.text.splitlines())
            return rules

        return self._robots.get(root, load).can_fetch(AGENT_TOKEN, url)

    def _download(self, url: str, params, headers: dict | None) -> httpx.Response:
        with self._client.stream("GET", url, params=params, headers=headers) as stream:
            chunks, size = [], 0
            for chunk in stream.iter_bytes():
                size += len(chunk)
                if size > MAX_BYTES:
                    raise httpx.TransportError("the page is too large")
                chunks.append(chunk)
            kept = {k: v for k, v in stream.headers.items() if k not in ("content-encoding", "content-length")}
            return httpx.Response(stream.status_code, headers=kept, content=b"".join(chunks), request=stream.request)
