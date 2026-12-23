"""The office's web server.

It starts runs, tells the page what every agent is doing, and hands out finished reports. The page (office/page/)
asks /api/now about once a second while a run is going, so a phone and a computer always show the same thing.
"""

from __future__ import annotations

import mimetypes
import socket
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from insighthub.config import KEYS, SAVED_IN_APP, SHORTEST_PASSWORD, Settings, estimated_cost, load_settings, save_setting
from insighthub.schemas import AgentName, utc_now
from insighthub.storage import Storage

from .password import COOKIE, STAYS_FOR, Password, TooManyTries
from .runner import Busy, Runner

if TYPE_CHECKING:  # loaded later, see runner.py
    from insighthub.services import Services

PAGE = Path(__file__).parent / "page"
THIS_COMPUTER = {"127.0.0.1", "::1", "localhost"}
WITHOUT_PASSWORD = {"/api/hello", "/api/sign-in"}  # everything else under /api/ needs it
# Other programs can change these on Windows, and browsers refuse a script that is sent as plain text.
for ending, kind in (
    (".js", "text/javascript"),
    (".css", "text/css"),
    (".webmanifest", "application/manifest+json"),
    (".woff2", "font/woff2"),
):
    mimetypes.add_type(kind, ending)
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-cache",  # a phone always checks for a newer version of the page
}


class Work(BaseModel):
    question: str = Field(default="", max_length=300)
    agents: list[AgentName] = []  # for a briefing: only these. Empty = all six.


class SignIn(BaseModel):
    password: str = Field(max_length=200)


class Setting(BaseModel):
    name: Literal[SAVED_IN_APP]
    value: str = Field(max_length=400, pattern=r"^[\x21-\x7e]*$")  # keys and passwords have no spaces


def create_app(
    settings: Settings | None = None,
    storage: Storage | None = None,
    make_services: Callable[[], Services] | None = None,
    hosted: bool = False,  # True on a hosting service, where everyone needs the password
) -> FastAPI:
    settings = settings or load_settings()
    storage = storage or Storage(settings.database_url)
    password = Password(settings.app_password)
    on_wifi = password.is_set and not hosted  # the start command opens the office to other devices only with a password
    current = {"settings": settings}  # replaced when a key is added in the app

    def services() -> Services:
        from insighthub.services import build_services

        return build_services(current["settings"], storage)

    def keep(report) -> None:
        if not hosted:  # a hosting service may clear its disk at any time
            from insighthub.pipeline import save_files

            save_files(report, settings.reports_dir)

    runner = Runner(storage, make_services or services, keep)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        storage.close_abandoned_runs()
        clock = _daily_clock(settings, storage, runner) if settings.daily_briefing else None
        yield
        if clock:
            clock.shutdown(wait=False)
        runner.stop()

    app = FastAPI(title="InsightHub AI", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(GZipMiddleware, minimum_size=2000)

    def at_this_computer(request: Request) -> bool:
        """Is this the browser on the computer that the office runs on? The name in the address is checked too,
        so that another website cannot reach the office through the browser."""
        client = request.client.host if request.client else ""
        return not hosted and client in THIS_COMPUTER and request.url.hostname in THIS_COMPUTER

    def may_enter(request: Request) -> bool:
        return at_this_computer(request) or password.accepts(request.cookies.get(COOKIE))

    @app.middleware("http")
    async def guard(request: Request, call_next) -> Response:
        path = request.url.path
        if path.startswith("/api/"):
            if path not in WITHOUT_PASSWORD and not may_enter(request):
                return JSONResponse({"detail": "Sign in first."}, 401)
            if request.method != "GET" and "x-insighthub" not in request.headers:
                return JSONResponse({"detail": "This request did not come from the InsightHub page."}, 403)
        response = await call_next(request)
        for name, value in HEADERS.items():
            response.headers.setdefault(name, value)
        return response

    # ------------------------------------------------------------ signing in

    @app.get("/api/hello")
    def hello(request: Request) -> dict:
        return {"app": "InsightHub AI", "may_enter": may_enter(request)}

    @app.post("/api/sign-in")
    def sign_in(body: SignIn, response: Response) -> dict:
        try:
            cookie = password.cookie_for(body.password)
        except TooManyTries:
            raise HTTPException(429, "Too many wrong tries. Wait ten minutes, then try again.") from None
        if cookie is None:
            raise HTTPException(403, "That password is not right.")
        response.set_cookie(COOKIE, cookie, max_age=STAYS_FOR, httponly=True, samesite="lax", secure=hosted)
        return {"may_enter": True}

    @app.post("/api/sign-out")
    def sign_out(response: Response) -> dict:
        response.delete_cookie(COOKIE)
        return {}

    # ------------------------------------------------------------ what the page shows

    @app.get("/api/home")
    def home(request: Request) -> dict:
        now = current["settings"]
        saved = [
            {
                "id": run.run_id,
                "question": run.question,
                "period": run.period,
                "made": run.finished_at.isoformat(),
                "findings": findings,
                "cost": estimated_cost(run.usage) if run.usage else None,
            }
            for run, findings in storage.finished_runs()
        ]
        yesterday = utc_now().astimezone(now.timezone).date() - timedelta(days=1)
        return {
            "ai": now.ai_enabled,
            "covers": f"{yesterday:%A}, {yesterday.day} {yesterday:%B}",
            "daily_at": now.briefing_time if now.daily_briefing else None,
            "hosted": hosted,
            "keys": {name: bool(getattr(now, name.lower())) for name in KEYS} if at_this_computer(request) else None,
            "phone": _phone(request, now, on_wifi) if at_this_computer(request) else None,
            "saved": saved,
        }

    @app.get("/api/now")
    def now() -> dict:
        return runner.now()

    @app.get("/api/reports/{run_id}")
    def report(run_id: str) -> dict:
        from .view import report_view

        return report_view(_find(run_id), _cost(run_id))

    @app.get("/api/reports/{run_id}/page")
    def report_as_web_page(run_id: str) -> HTMLResponse:
        from insighthub.render import to_html

        found = _find(run_id)
        name = f"insighthub-{found.window.last_day.isoformat()}.html"
        return HTMLResponse(
            to_html(found),
            headers={
                "Content-Disposition": f'attachment; filename="{name}"',
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
            },
        )

    def _find(run_id: str):
        found = storage.report(run_id)
        if found is None:
            raise HTTPException(404, "This report no longer exists.")
        return found

    def _cost(run_id: str) -> float | None:
        run = storage.run(run_id)
        return estimated_cost(run.usage) if run and run.usage else None

    # ------------------------------------------------------------ putting the agents to work

    @app.post("/api/runs", status_code=202)
    def start(work: Work) -> dict:
        try:
            return {"id": runner.start(work.question.strip() or None, work.agents)}
        except Busy:
            raise HTTPException(409, "Your agents are already at work.") from None

    @app.post("/api/stop")
    def stop() -> dict:
        runner.stop()
        return {}

    @app.delete("/api/reports/{run_id}")
    def delete(run_id: str) -> dict:
        _find(run_id)  # only finished reports, never a run that is still going
        storage.delete_run(run_id)
        return {}

    # ------------------------------------------------------------ settings, only at this computer

    @app.post("/api/settings")
    def change(setting: Setting, request: Request) -> dict:
        if not at_this_computer(request):
            raise HTTPException(403, "Keys and the password can only be changed on the computer InsightHub runs on.")
        if setting.name == "APP_PASSWORD" and len(setting.value) < SHORTEST_PASSWORD:
            raise HTTPException(422, f"Use at least {SHORTEST_PASSWORD} characters.")
        works, message = True, "Saved."
        if setting.name in KEYS and setting.value:
            works, message = _try_key(setting, current["settings"], storage)
        if works:
            save_setting(setting.name, setting.value)
            current["settings"] = load_settings()
            password.change(current["settings"].app_password)
        return {"works": works, "message": message}

    app.mount("/", StaticFiles(directory=PAGE, html=True), name="page")
    return app


def _try_key(setting: Setting, settings: Settings, storage: Storage) -> tuple[bool, str]:
    """Use a new key once before saving it, so that a typing mistake shows up right away."""
    from insighthub.checkup import try_key
    from insighthub.services import build_services

    trial = replace(settings, **{setting.name.lower(): setting.value})
    return try_key(setting.name, build_services(trial, storage))


def _phone(request: Request, settings: Settings, on_wifi: bool) -> dict:
    """How to open the office on a phone that is on the same Wi-Fi."""
    address = wifi_address()
    return {
        "address": f"http://{address}:{request.url.port}" if address else None,
        "ready": on_wifi,
        "restart": bool(settings.app_password) and not on_wifi,
    }


def wifi_address() -> str | None:
    """This computer's address in its own network, for example 192.168.1.23."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # picks the network, sends nothing
        except OSError:
            return None
        address = probe.getsockname()[0]
    return None if address.startswith("127.") else address


def _daily_clock(settings: Settings, storage: Storage, runner: Runner):
    """Makes the briefing every day, and right now if today's is missing. A free hosting service sleeps
    when nobody visits, so there the briefing starts when the first person opens the page."""
    from apscheduler.schedulers.background import BackgroundScheduler

    from insighthub.scheduler import briefing_is_missing, daily_job

    clock = BackgroundScheduler(timezone=settings.timezone)

    def make() -> None:
        try:
            runner.start()
        except Busy:  # answering a question right now, so try again a little later
            clock.add_job(make, "date", run_date=datetime.now(settings.timezone) + timedelta(minutes=3))

    clock.add_job(make, **daily_job(settings))
    clock.start()
    if briefing_is_missing(settings, storage):
        make()
    return clock
