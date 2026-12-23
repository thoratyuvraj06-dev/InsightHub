"""Command line: python -m insighthub <command>"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import date

from .config import ROOT, load_settings


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # Windows consoles may not use UTF-8
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(prog="python -m insighthub", description="InsightHub AI")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("office", help="open the office in your browser")
    commands.add_parser("check", help="test every key, service and feed")
    briefing = commands.add_parser("briefing", help="make the daily briefing (default: for yesterday)")
    briefing.add_argument("--day", type=date.fromisoformat, metavar="YYYY-MM-DD")
    ask = commands.add_parser("ask", help="ask one question")
    ask.add_argument("question")
    dashboard = commands.add_parser("dashboard", help="open the dashboard in your browser")
    dashboard.add_argument("--demo", action="store_true", help="use invented sample data: no keys, no internet")
    commands.add_parser("schedule", help="make the briefing every day at BRIEFING_TIME")
    args = parser.parse_args()

    try:
        settings = load_settings()
    except ValueError as error:
        print(error)
        return 2

    if args.command == "office":
        return _office(settings)
    if args.command == "dashboard":
        return _dashboard(args.demo)
    if args.command == "schedule":
        from .scheduler import start

        start(settings)
        return 0
    if args.command == "check":
        return _check(settings)

    from .pipeline import run, save_files

    question = getattr(args, "question", None)
    if question is not None and not question.strip():
        print("Please type a question.")
        return 2
    try:
        report = run(
            question=question,
            day=getattr(args, "day", None),
            settings=settings,
            on_progress=lambda step: print(f"  {step.message}"),
        )
    except Exception as error:
        print(f"The run failed: {type(error).__name__}: {error}")
        return 1
    print(f"\n{report.title}\n")
    for point in report.summary:
        print(f"- {point.text}")
        for finding_id in point.finding_ids[:2]:
            print(f"    {report.finding(finding_id).original_url}")
    for missing in report.not_answered:
        print(f"Not answered: {missing}")
    if not report.findings:
        print("Nothing could be reported. What went wrong:")
        for gap in report.gaps:
            print(f"- {gap}")
    for path in save_files(report, settings.reports_dir):
        print(f"\nSaved {path}")
    return 0


def _office(settings) -> int:
    """Start the office. A hosting service says which port to use, in PORT. Everywhere else it opens the browser."""
    import uvicorn

    from office.server import create_app, wifi_address

    if port := os.getenv("PORT"):
        if not settings.app_password:
            print("Set APP_PASSWORD first. Without it, anyone who finds this address could use your OpenAI key.")
            return 2
        uvicorn.run(create_app(settings, hosted=True), host="0.0.0.0", port=int(port), proxy_headers=False, access_log=False)
        return 0

    port = _free_port(range(8000, 8010))
    if port is None:
        return 0
    # Other devices can only connect when there is a password.
    host = "0.0.0.0" if settings.app_password else "127.0.0.1"
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(settings), host=host, port=port, proxy_headers=False, access_log=False, log_level="warning"
        )
    )

    def greet() -> None:
        while not server.started:
            time.sleep(0.1)
        print(f"InsightHub is open at http://127.0.0.1:{port}")
        if settings.app_password and (address := wifi_address()):
            print(f"On a phone with the same Wi-Fi: http://{address}:{port}")
        webbrowser.open(f"http://127.0.0.1:{port}")

    threading.Thread(target=greet, daemon=True).start()
    server.run()
    return 0


def _free_port(ports: range) -> int | None:
    """The first port that nothing uses. If the office is already open, show that one instead and return None."""
    import socket

    import httpx

    for port in ports:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.settimeout(0.5)
            if probe.connect_ex(("127.0.0.1", port)):
                return port
        try:
            hello = httpx.get(f"http://127.0.0.1:{port}/api/hello", timeout=3).json()
        except (httpx.HTTPError, ValueError):
            continue
        if isinstance(hello, dict) and hello.get("app") == "InsightHub AI":
            print("InsightHub is already open. Showing it in your browser.")
            webbrowser.open(f"http://127.0.0.1:{port}")
            return None
    raise SystemExit("Ports 8000 to 8009 are all in use. Close another program and try again.")


def _dashboard(demo: bool) -> int:
    environment = dict(os.environ)
    if demo:
        from .demo import build_demo

        print("Preparing the sample data ...")
        try:
            environment["DATABASE_URL"] = build_demo()
        except PermissionError:
            print("The sample dashboard is already open in another window. Close that one first.")
            return 1
        environment["INSIGHTHUB_DEMO"] = "1"
    command = [sys.executable, "-m", "streamlit", "run", str(ROOT / "dashboard" / "app.py")]
    try:
        return subprocess.call(command, env=environment, cwd=ROOT)
    except KeyboardInterrupt:
        return 0


def _check(settings) -> int:
    from .checkup import check_feeds, check_services
    from .services import build_services

    services = build_services(settings)
    marks = {"ok": "OK    ", "failed": "FAILED", "off": "off   "}
    print("Keys and services")
    for result in check_services(services):
        print(f"  {marks[result.state]}  {result.name}: {result.message}")
    print("\nFeeds and watched pages")
    results = check_feeds(services)
    for result in sorted(results, key=lambda r: (r.state != "failed", r.name)):
        print(f"  {marks[result.state]}  {result.name}: {result.message}")
    failed = sum(result.state == "failed" for result in results)
    print(f"\n{len(results) - failed} of {len(results)} feeds and pages work.")
    if failed:
        print("Failed ones are skipped during a run. To fix or remove one, edit config/sources.yaml.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
