"""Runs one briefing or one question from start to finish and saves the result."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from pathlib import Path

from .agents.main_agent import Request
from .config import Settings, load_settings
from .graph import build_graph
from .render import to_html, to_markdown
from .schemas import AgentName, IntelligenceReport
from .services import Services, Step, build_services
from .stopping import Stopped


def run(
    question: str | None = None,
    day: date | None = None,
    agents: list[AgentName] | None = None,
    services: Services | None = None,
    settings: Settings | None = None,
    on_progress: Callable[[Step], None] | None = None,
    run_id: str | None = None,
) -> IntelligenceReport:
    """question=None makes the daily briefing for `day` (default: yesterday).

    `agents` limits a briefing to some of the specialists. For a question the Main Agent picks them.
    """
    services = services or build_services(settings or load_settings())
    storage = services.storage
    run_id = run_id or storage.start_run("question" if question else "briefing", question)

    def tell(message: str, **parts) -> None:
        services.stop.check()
        storage.log(run_id, message)
        if on_progress:
            on_progress(Step(message, **parts))

    def tokens_used() -> dict:
        return services.llm.usage if services.llm else {}

    services.tell = tell
    try:
        request = Request(question=question, day=day, agents=agents or [])
        report = build_graph().invoke({"run_id": run_id, "request": request, "reports": []}, context=services)["report"]
        storage.finish_run(report, tokens_used())
    except Stopped:
        storage.end_run(run_id, "stopped", "You stopped this run.", tokens_used())
        raise
    except Exception as error:
        storage.end_run(run_id, "failed", f"{type(error).__name__}: {error}", tokens_used())
        raise
    return report


def save_files(report: IntelligenceReport, folder: Path) -> list[Path]:
    """Write the report as Markdown and as a web page that opens in any browser."""
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"{report.window.last_day.isoformat()}-briefing" if not report.question else f"question-{report.run_id}"
    paths = [folder / f"{stem}.md", folder / f"{stem}.html"]
    paths[0].write_text(to_markdown(report), encoding="utf-8")
    paths[1].write_text(to_html(report), encoding="utf-8")
    return paths
