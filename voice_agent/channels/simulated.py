"""Scripted channel: replays queued answers so tests and `--case` runs are reproducible."""
from collections import deque


class ScriptedChannel:
    def __init__(self, presses: list[str] | None = None, replies: list[str] | None = None):
        self._presses = deque(presses or [])
        self._replies = deque(replies or [])
        self.messages: list[str] = []  # everything the agent said, for assertions

    def say(self, text: str) -> None:
        self.messages.append(text)

    def press_key(self, prompt: str) -> str:
        self.messages.append(prompt)
        return self._presses.popleft() if self._presses else ""

    def reply(self, prompt: str) -> str:
        self.messages.append(prompt)
        return self._replies.popleft() if self._replies else ""
