"""Interactive terminal channel: a human types keys and replies as the customer."""
from typing import Protocol


class Channel(Protocol):
    def say(self, text: str) -> None: ...
    def press_key(self, prompt: str) -> str: ...
    def reply(self, prompt: str) -> str: ...


class CliChannel:
    def say(self, text: str) -> None:
        print(f"Agent: {text}")

    def press_key(self, prompt: str) -> str:
        return input(prompt).strip()

    def reply(self, prompt: str) -> str:
        return input(f"{prompt} ").strip()
