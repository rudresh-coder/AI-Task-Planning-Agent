"""Deterministic helpers for testing and using Streamlit duplicate-submit protection."""

from __future__ import annotations


class SubmissionProtection:
    def __init__(self, cooldown_seconds: float = 1.5, now_fn=None):
        self.cooldown_seconds = cooldown_seconds
        self.now_fn = now_fn or __import__("time").time
        self.is_generating = False
        self.last_submit_ts = 0.0

    def can_submit(self, goal: str) -> tuple[bool, str]:
        if not goal.strip():
            return False, "empty_goal"
        if self.is_generating:
            return False, "in_flight"
        now = self.now_fn()
        if now - self.last_submit_ts < self.cooldown_seconds:
            return False, "cooldown"
        return True, "accepted"

    def start(self) -> None:
        self.is_generating = True
        self.last_submit_ts = self.now_fn()

    def finish(self) -> None:
        self.is_generating = False

    def submit(self, goal: str) -> tuple[bool, str]:
        accepted, reason = self.can_submit(goal)
        if accepted:
            self.start()
        return accepted, reason
