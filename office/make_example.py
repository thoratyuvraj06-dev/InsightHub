"""Records the example that anyone can watch without a password: python -m office.make_example

The real agents do one briefing on the invented world of insighthub/demo.py, and every step is written down with a
time. The page plays it back. Run this again after a change to the report or to what the agents say.
"""

from __future__ import annotations

import json
import random
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from insighthub.demo import demo_services
from insighthub.pipeline import run
from insighthub.services import Step

from .view import report_view

EXAMPLE = Path(__file__).parent / "page" / "example.json"
MORNING = datetime(2026, 12, 21, 11, 42, tzinfo=UTC)


def record() -> dict:
    pace, clock, steps = random.Random(7), 500, []

    def write_down(step: Step) -> None:
        nonlocal clock
        if step.agent:
            steps.append(
                {
                    "at": clock,
                    "agent": str(step.agent),
                    "step": {"doing": step.doing, "done": step.done, "total": step.total, "detail": step.detail},
                }
            )
            clock += pace.randint(250, 750)

    with tempfile.TemporaryDirectory() as folder:
        services = demo_services(f"sqlite:///{(Path(folder) / 'example.db').as_posix()}", now=MORNING)
        report = run(services=services, on_progress=write_down)
        services.storage.engine.dispose()
    report.run_id = "example"
    return {"steps": steps, "report": report_view(report)}


if __name__ == "__main__":
    recorded = record()
    EXAMPLE.write_text(json.dumps(recorded, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(recorded['steps'])} steps in {recorded['steps'][-1]['at'] / 1000:.0f} seconds, saved in {EXAMPLE}")
