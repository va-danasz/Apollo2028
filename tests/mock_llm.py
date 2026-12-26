"""A stand-in for the LLM: gives prepared answers and remembers the prompts. No server needed."""

from typing import NamedTuple

from apollo_debrief.llm.client import LlmError


class Call(NamedTuple):
    system: str
    user: str
    seed: int | None


class MockLlm:
    """MockLlm("first", LlmError("down"), "third"): one per call, in this order; an exception is raised."""

    model = "mock"

    def __init__(self, *answers: str | LlmError):
        self._answers = list(answers)
        self.calls: list[Call] = []

    def complete(self, system: str, user: str, seed: int | None = None) -> str:
        self.calls.append(Call(system, user, seed))
        assert self._answers, f"MockLlm has no answer left for call {len(self.calls)}"
        answer = self._answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer
