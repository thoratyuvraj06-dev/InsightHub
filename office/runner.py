"""Does one run at a time in the background, and always knows what every agent is doing."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from insighthub.schemas import AgentName, IntelligenceReport
from insighthub.stopping import Stopped, StopSign
from insighthub.storage import Storage

if TYPE_CHECKING:  # the agents' packages are large, so they are only loaded when the first run starts
    from insighthub.services import Services, Step


class Busy(Exception):
    """The agents are already working on something."""


@dataclass
class LiveRun:
    run_id: str
    question: str | None
    agents: list[str]  # who works on it. For a question this is empty until the Main Agent has decided.
    began: float = field(default_factory=time.time)
    doing: dict[str, dict] = field(default_factory=dict)  # agent -> its latest step
    stop: StopSign = field(default_factory=StopSign)


class Runner:
    def __init__(
        self,
        storage: Storage,
        make_services: Callable[[], Services],
        keep: Callable[[IntelligenceReport], object] = lambda report: None,  # called with every finished report
    ):
        self._storage, self._make_services, self._keep = storage, make_services, keep
        self._lock = threading.Lock()
        self.live: LiveRun | None = None
        self.ended: dict | None = None  # how the last run ended

    def start(self, question: str | None = None, agents: list[AgentName] | None = None) -> str:
        with self._lock:
            if self.live:
                raise Busy
            run_id = self._storage.start_run("question" if question else "briefing", question)
            chosen = [] if question else [a.value for a in AgentName if not agents or a in agents]
            self.live = LiveRun(run_id, question, chosen)
        threading.Thread(target=self._work, args=(self.live, agents), daemon=True).start()
        return run_id

    def stop(self) -> None:
        if live := self.live:
            live.stop.set()

    def _work(self, live: LiveRun, agents: list[AgentName] | None) -> None:
        from insighthub.pipeline import run

        def note(step: Step) -> None:
            if step.agents:
                live.agents = [str(agent) for agent in step.agents]
            if step.agent:
                live.doing[str(step.agent)] = {
                    "doing": step.doing, "done": step.done, "total": step.total, "detail": step.detail,
                }  # fmt: skip

        status, problem = "finished", ""
        try:
            try:
                services = replace(self._make_services(), stop=live.stop)
            except Exception as error:
                self._storage.end_run(live.run_id, "failed", str(error))
                raise
            report = run(question=live.question, agents=agents, services=services, run_id=live.run_id, on_progress=note)
            self._keep(report)
        except Stopped:
            status = "stopped"
        except Exception as error:
            status, problem = "failed", str(error) or type(error).__name__
        with self._lock:
            self.ended = {"id": live.run_id, "status": status, "problem": problem}
            self.live = None

    def now(self) -> dict:
        live = self.live
        run = live and {
            "id": live.run_id,
            "question": live.question,
            "agents": live.agents,
            "seconds": round(time.time() - live.began),
            "doing": dict(live.doing),
            "stopping": live.stop.is_set(),
        }
        return {"run": run, "ended": self.ended}
