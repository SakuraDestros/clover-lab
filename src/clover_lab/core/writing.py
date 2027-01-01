"""Opt-in directions for a single writing request. No changes to stored profiles."""

from enum import Enum


class WritingMode(str, Enum):
    DEFAULT = "Default"
    BRIEF = "Brief plan"
    DIRECT = "Write now"
    PROMPT = "Prompt only"

    @classmethod
    def available(cls, backend_id):
        if backend_id == "tandem":
            return tuple(cls)
        return (cls.DEFAULT, cls.PROMPT)

    @staticmethod
    def allowance(max_tokens: int) -> int:
        # Keep at least three quarters of a short reply for the requested text.
        return min(128, max_tokens // 4)

    def hint(self, max_tokens: int) -> str:
        if self is self.DEFAULT:
            return ""
        if self is self.BRIEF:
            n = self.allowance(max_tokens)
            return (f"Clover asks Tandem to use up to {n} of {max_tokens:,} tokens for planning "
                    "and save the prose for the answer.")
        if self is self.DIRECT:
            return "Clover asks Tandem to skip the thinking pass and start with the requested text."
        return "Clover adds a short writing instruction to the system prompt. No server controls change."

    def instruction(self) -> str:
        if self is self.DEFAULT:
            return ""
        if self is self.DIRECT:
            return ("For this reply, begin immediately with the requested writing. "
                    "Skip the preamble and give the finished piece once.")
        return ("For this reply, limit planning to a few brief cues about the direction and ending. "
                "Save the prose and dialogue for the final answer. Begin with the requested text "
                "and write it once. Skip outlines and alternate drafts unless requested.")

    def options(self, backend_id: str, max_tokens: int) -> dict:
        if self not in self.available(backend_id):
            raise ValueError("This writing option needs Tandem. Choose Prompt only or Default.")
        if self is self.BRIEF:
            return {"reasoning_budget_tokens": self.allowance(max_tokens)}
        if self is self.DIRECT:
            return {"chat_template_kwargs": {"enable_thinking": False}}
        return {}
