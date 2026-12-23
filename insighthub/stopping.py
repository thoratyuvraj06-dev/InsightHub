"""Lets a person stop a run. Everything that takes time looks at the stop sign first."""

from __future__ import annotations

import threading


class Stopped(Exception):
    """Raised inside a run after the person pressed Stop."""


class StopSign(threading.Event):
    def check(self) -> None:
        if self.is_set():
            raise Stopped("The run was stopped.")

    def pause(self, seconds: float) -> None:
        """Wait, but not a moment longer than needed once someone presses Stop."""
        self.wait(seconds)
        self.check()
