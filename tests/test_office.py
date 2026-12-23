"""The office's web server: who gets in, one run at a time, and what the page is given."""

import json
import re
import threading
import time
from dataclasses import replace
from datetime import timedelta

import pytest
from conftest import NOW
from fastapi.testclient import TestClient

from insighthub import checkup, config
from insighthub.demo import demo_services
from insighthub.schemas import AgentName
from insighthub.storage import Storage
from office import server
from office.make_example import EXAMPLE, record
from office.password import MOST_TRIES, Password, TooManyTries

PAGE = {"X-InsightHub": "1"}  # sent by the page with everything that changes something
LONG_ENOUGH = "correct horse battery"


@pytest.fixture
def office(tmp_path, monkeypatch):
    """Opens the office on the invented world. `at` is where the visitor sits, `name` the address they typed."""
    monkeypatch.setattr(config, "private_folder", lambda: tmp_path / "private")
    url = f"sqlite:///{(tmp_path / 'office.db').as_posix()}"
    storage = Storage(url)
    opened = []

    def open_office(password=None, hosted=False, at="127.0.0.1", name="127.0.0.1:8000", make_services=None, **changes):
        settings = replace(
            config.load_settings(tmp_path / "none"),
            database_url=url,
            app_password=password,
            reports_dir=tmp_path / "reports",
            **changes,
        )
        make = make_services or (lambda: demo_services(url, now=NOW))
        app = server.create_app(settings, storage, make, hosted=hosted)
        visitor = TestClient(app, base_url=f"http://{name}", client=(at, 50000))
        visitor.__enter__()
        opened.append(visitor)
        visitor.storage = storage
        return visitor

    yield open_office
    for visitor in opened:
        visitor.__exit__(None, None, None)


def wait_for_the_end(visitor, seconds=30) -> dict:
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        now = visitor.get("/api/now").json()
        if now["run"] is None:
            return now["ended"]
        time.sleep(0.05)
    raise AssertionError("the run did not end")


# ---------------------------------------------------------------- who gets in


def test_the_page_opens_for_everyone_and_names_its_author(office):
    answer = office(hosted=True, password=LONG_ENOUGH, at="203.0.113.9", name="office.example").get("/")
    assert answer.status_code == 200 and "by Yuvraj Thorat" in answer.text
    assert "default-src 'self'" in answer.headers["content-security-policy"]


def test_no_password_is_needed_at_the_computer_itself(office):
    visitor = office()
    assert visitor.get("/api/hello").json()["may_enter"] is True
    assert visitor.get("/api/home").status_code == 200


@pytest.mark.parametrize(
    "where",
    [
        {"at": "192.168.1.50", "name": "192.168.1.23:8000"},  # a phone in the same network
        {"at": "127.0.0.1", "name": "attacker.example"},  # another website, through the browser on this computer
        {"at": "127.0.0.1", "name": "127.0.0.1", "hosted": True},  # a hosting service: nobody is "at the computer"
    ],
)
def test_everyone_else_needs_the_password(office, where):
    visitor = office(password=LONG_ENOUGH, **where)
    assert visitor.get("/api/hello").json()["may_enter"] is False
    for method, path in (
        ("GET", "/api/home"), ("GET", "/api/now"), ("GET", "/api/reports/x"), ("GET", "/api/reports/x/page"),
        ("POST", "/api/runs"), ("POST", "/api/stop"), ("POST", "/api/settings"), ("DELETE", "/api/reports/x"),
    ):  # fmt: skip
        assert visitor.request(method, path, headers=PAGE).status_code == 401, path


def test_signing_in_opens_the_office(office):
    phone = office(password=LONG_ENOUGH, at="192.168.1.50", name="192.168.1.23:8000")
    assert phone.post("/api/sign-in", json={"password": "wrong"}, headers=PAGE).status_code == 403
    assert phone.get("/api/home").status_code == 401
    answer = phone.post("/api/sign-in", json={"password": LONG_ENOUGH}, headers=PAGE)
    assert (
        answer.status_code == 200 and "HttpOnly" in answer.headers["set-cookie"] and LONG_ENOUGH not in str(answer.headers)
    )
    home = phone.get("/api/home")
    assert home.status_code == 200 and home.json()["keys"] is None  # settings belong to the computer
    assert phone.post("/api/settings", json={"name": "FRED_API_KEY", "value": "x"}, headers=PAGE).status_code == 403
    phone.post("/api/sign-out", headers=PAGE)
    assert phone.get("/api/home").status_code == 401


def test_a_hosted_office_sends_its_cookie_only_over_https(office):
    visitor = office(password=LONG_ENOUGH, hosted=True, at="10.0.0.1", name="office.example")
    assert "Secure" in visitor.post("/api/sign-in", json={"password": LONG_ENOUGH}, headers=PAGE).headers["set-cookie"]


def test_another_website_cannot_start_a_run(office):
    visitor = office()
    assert visitor.post("/api/runs", json={}).status_code == 403  # a form on another site cannot add the page's header
    assert visitor.storage.runs() == []


def test_the_cookie_cannot_be_invented_and_ends(monkeypatch):
    password = Password(LONG_ENOUGH)
    cookie = password.cookie_for(LONG_ENOUGH)
    assert password.accepts(cookie)
    until, _, signature = cookie.partition(".")
    for fake in (
        None,
        "",
        "x",
        f"{until}.",
        f"{int(until) + 1}.{signature}",
        f"{'9' * 5000}.{signature}",
        f"²{until}.{signature}",
    ):
        assert not password.accepts(fake)
    assert not Password("another password").accepts(cookie)  # a new password signs everyone out
    assert not Password(None).accepts(Password("").cookie_for("") or cookie)
    monkeypatch.setattr(time, "time", lambda: int(until) + 1)
    assert not password.accepts(cookie)


def test_guessing_is_stopped_but_signed_in_devices_stay_in():
    password = Password(LONG_ENOUGH)
    cookie = password.cookie_for(LONG_ENOUGH)
    for _ in range(MOST_TRIES):
        assert password.cookie_for("guess") is None
    with pytest.raises(TooManyTries):
        password.cookie_for(LONG_ENOUGH)
    assert password.accepts(cookie)


# ---------------------------------------------------------------- the work


def test_a_briefing_from_start_to_saved_report(office, tmp_path):
    visitor = office()
    started = visitor.post("/api/runs", json={}, headers=PAGE)
    assert started.status_code == 202
    ended = wait_for_the_end(visitor)
    assert ended == {"id": started.json()["id"], "status": "finished", "problem": ""}

    saved = visitor.get("/api/home").json()["saved"]
    assert [r["id"] for r in saved] == [ended["id"]] and saved[0]["findings"] > 10
    report = visitor.get(f"/api/reports/{ended['id']}").json()
    assert set(report["agents"]) == {a.value for a in AgentName} and report["summary"] and report["prices"]
    known = {story["id"] for story in report["stories"]}
    for point in report["summary"] + report["connections"] + report["watch"]:
        assert set(point["stories"]) <= known  # every button on the page leads somewhere
    for story in report["stories"]:
        assert all(claim["links"] and claim["links"][0]["url"].startswith("https://") for claim in story["claims"])
    assert any("900" in removed["text"] for removed in report["removed"])  # the invented number did not get through
    assert sorted(p.suffix for p in (tmp_path / "reports").iterdir()) == [".html", ".md"]

    page = visitor.get(f"/api/reports/{ended['id']}/page")
    assert "attachment" in page.headers["content-disposition"] and "InsightHub AI by Yuvraj Thorat" in page.text


def test_a_question_and_some_of_the_agents(office):
    visitor = office()
    visitor.post("/api/runs", json={"question": "  What do the sample stories say about housing policy? "}, headers=PAGE)
    answer = visitor.get(f"/api/reports/{wait_for_the_end(visitor)['id']}").json()
    assert answer["question"] == answer["title"] == "What do the sample stories say about housing policy?"

    visitor.post("/api/runs", json={"agents": ["sports", "financial"]}, headers=PAGE)
    briefing = visitor.get(f"/api/reports/{wait_for_the_end(visitor)['id']}").json()
    assert briefing["agents"] == ["financial", "sports"] and {s["agent"] for s in briefing["stories"]} == {
        "financial",
        "sports",
    }
    assert visitor.post("/api/runs", json={"agents": ["astrology"]}, headers=PAGE).status_code == 422
    assert visitor.post("/api/runs", json={"question": "x" * 301}, headers=PAGE).status_code == 422


def slow_world(url: str, hold: threading.Event):
    """The invented world, in which every answer of the AI waits until `hold` is set."""

    def make():
        services = demo_services(url, now=NOW)
        ask = services.llm.ask

        def wait_then_ask(*args, **options):
            hold.wait(20)
            return ask(*args, **options)

        services.llm.ask = wait_then_ask
        return services

    return make


def test_one_run_at_a_time_and_stop(office, tmp_path):
    hold = threading.Event()
    visitor = office(make_services=slow_world(f"sqlite:///{(tmp_path / 'office.db').as_posix()}", hold))
    first = visitor.post("/api/runs", json={}, headers=PAGE).json()["id"]
    assert visitor.post("/api/runs", json={}, headers=PAGE).status_code == 409
    until = time.monotonic() + 20
    while "sports" not in (now := visitor.get("/api/now").json())["run"]["doing"] and time.monotonic() < until:
        time.sleep(0.05)
    assert now["run"]["id"] == first and len(now["run"]["agents"]) == 6

    visitor.post("/api/stop", headers=PAGE)
    assert visitor.get("/api/now").json()["run"]["stopping"] is True
    hold.set()
    assert wait_for_the_end(visitor)["status"] == "stopped"
    assert visitor.storage.run(first).status == "stopped" and visitor.get("/api/home").json()["saved"] == []
    assert visitor.post("/api/runs", json={}, headers=PAGE).status_code == 202  # ready for the next one
    assert wait_for_the_end(visitor)["status"] == "finished"


def test_a_run_that_cannot_start_says_why(office):
    def broken():
        raise RuntimeError("config/sources.yaml has a mistake")

    visitor = office(make_services=broken)
    run_id = visitor.post("/api/runs", json={}, headers=PAGE).json()["id"]
    assert wait_for_the_end(visitor) == {"id": run_id, "status": "failed", "problem": "config/sources.yaml has a mistake"}
    assert visitor.storage.run(run_id).status == "failed"


def test_deleting_a_report(office):
    visitor = office()
    visitor.post("/api/runs", json={"agents": ["sports"]}, headers=PAGE)
    run_id = wait_for_the_end(visitor)["id"]
    assert visitor.delete(f"/api/reports/{run_id}", headers=PAGE).status_code == 200
    assert visitor.get(f"/api/reports/{run_id}").status_code == 404 and visitor.storage.events(run_id) == []
    assert visitor.delete(f"/api/reports/{run_id}", headers=PAGE).status_code == 404


# ---------------------------------------------------------------- settings and the daily briefing


def test_a_key_is_tried_saved_outside_the_project_and_never_shown(office, tmp_path, monkeypatch):
    visitor, key = office(), "sk-test-1234567890"
    monkeypatch.setattr(checkup, "_openai", lambda services: f"models for {services.settings.openai_api_key[:3]}")
    assert visitor.get("/api/home").json()["ai"] is False
    answer = visitor.post("/api/settings", json={"name": "OPENAI_API_KEY", "value": key}, headers=PAGE)
    assert answer.json() == {"works": True, "message": "Saved. It works: models for sk-"}
    assert key in (tmp_path / "private" / ".env").read_text()
    home = visitor.get("/api/home")
    assert home.json()["ai"] is True and home.json()["keys"]["OPENAI_API_KEY"] is True and key not in home.text

    visitor.post("/api/settings", json={"name": "OPENAI_API_KEY", "value": ""}, headers=PAGE)
    assert visitor.get("/api/home").json()["ai"] is False


def test_a_key_that_does_not_work_is_not_saved(office, tmp_path, monkeypatch):
    def refuse(services):
        raise ValueError("not allowed")

    monkeypatch.setattr(checkup, "_economy", refuse)
    answer = office().post("/api/settings", json={"name": "FRED_API_KEY", "value": "abc"}, headers=PAGE).json()
    assert (
        answer == {"works": False, "message": "It did not work: not allowed"}
        and not (tmp_path / "private" / ".env").exists()
    )


def test_a_password_for_the_phone(office):
    visitor = office()
    assert visitor.get("/api/home").json()["phone"]["ready"] is False
    assert visitor.post("/api/settings", json={"name": "APP_PASSWORD", "value": "short"}, headers=PAGE).status_code == 422
    assert visitor.post("/api/settings", json={"name": "APP_PASSWORD", "value": "long-enough"}, headers=PAGE).json()["works"]
    assert visitor.get("/api/home").json()["phone"]["restart"] is True  # other devices can connect after a restart
    assert visitor.post("/api/settings", json={"name": "PATH", "value": "x"}, headers=PAGE).status_code == 422


def test_the_daily_briefing_starts_when_today_has_none(office, monkeypatch):
    monkeypatch.setattr("insighthub.scheduler.utc_now", lambda: NOW)
    visitor = office(daily_briefing=True, briefing_time="06:30")
    assert wait_for_the_end(visitor)["status"] == "finished"
    assert len(visitor.get("/api/home").json()["saved"]) == 1
    again = office(daily_briefing=True, briefing_time="06:30")  # for example after a restart
    assert again.get("/api/now").json() == {"run": None, "ended": None}


def test_a_briefing_by_some_agents_does_not_replace_the_daily_one(demo, monkeypatch):
    from insighthub import scheduler
    from insighthub.pipeline import run

    monkeypatch.setattr(scheduler, "utc_now", lambda: NOW)
    settings = replace(demo.settings, briefing_time="06:30")
    run(services=demo, agents=[AgentName.SPORTS])
    assert scheduler.briefing_is_missing(settings, demo.storage)
    run(services=demo)
    assert not scheduler.briefing_is_missing(settings, demo.storage)
    monkeypatch.setattr(scheduler, "utc_now", lambda: NOW + timedelta(days=1))
    assert scheduler.briefing_is_missing(settings, demo.storage)


# ---------------------------------------------------------------- the page itself


def test_the_page_knows_every_agent():
    text = (server.PAGE / "js" / "agents.js").read_text(encoding="utf-8")
    people = re.findall(r"^  (\w+): \{ name:", text, re.M)
    assert sorted(people) == sorted([*(a.value for a in AgentName), "verification", "main"])


def test_the_example_is_up_to_date():
    """If this fails after a change to the report, run: python -m office.make_example"""
    saved = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    assert saved["report"] == record()["report"]


def test_files_are_sent_with_the_right_type(office):
    visitor = office()
    for path, kind in (
        ("/js/app.js", "text/javascript"),
        ("/app.css", "text/css"),
        ("/manifest.webmanifest", "application/manifest+json"),
    ):
        assert visitor.get(path).headers["content-type"].startswith(kind)


def test_the_app_can_be_installed_on_a_phone():
    manifest = json.loads((server.PAGE / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert manifest["display"] == "standalone" and {"192x192", "512x512"} <= {icon["sizes"] for icon in manifest["icons"]}
    assert all((server.PAGE / icon["src"]).exists() for icon in manifest["icons"])


def test_a_closed_insighthub_can_still_say_how_to_start_it():
    """The browser keeps off.html (see sw.js). Everything that page uses has to be kept with it."""
    kept = re.search(r"const FILES = \[(.+)\]", (server.PAGE / "sw.js").read_text(encoding="utf-8")).group(1)
    files = re.findall(r"'([^']+)'", kept)
    assert "off.html" in files and all((server.PAGE / file).is_file() for file in files)
    page = (server.PAGE / "off.html").read_text(encoding="utf-8")
    assert "Start InsightHub.bat" in page and set(re.findall(r'(?:src|href)="([^"]+)"', page)) <= set(files)


def test_the_art_is_credited():
    credits = (server.PAGE / "CREDITS.txt").read_text(encoding="utf-8")
    assert "Copyright (c) 2026 Pablo De Lucca" in credits and "MIT License" in credits
    assert "Pixel Agents" in (server.PAGE / "index.html").read_text(encoding="utf-8")
