"""Plan the actual API messages before sending. No model, database or GUI dependency."""
from __future__ import annotations
from dataclasses import dataclass
import json

from .models import GenerationSettings, RuntimeSettings
from .writing import WritingMode


def estimate(text: str) -> int:
    # Approximation only. Allow more space for non-ASCII prompts and chat templates.
    ascii_count = sum(c.isascii() for c in text)
    return (ascii_count + 2) // 3 + 2 * (len(text) - ascii_count)


def cost(text: str) -> int:
    return 10 + estimate(text)


@dataclass(frozen=True)
class RequestPlan:
    payload: dict
    window: int
    prompt_tokens: int
    margin: int
    included: int
    omitted: int
    writing: WritingMode = WritingMode.DEFAULT

    def summary(self) -> str:
        return (f"~{self.prompt_tokens:,} input  +  {self.payload['max_tokens']:,} reply  +  "
                f"{self.margin:,} reserve   /   {self.window:,} session tokens\n"
                f"{self.included} prior exchanges included, {self.omitted} omitted. "
                "Token counts are estimates.")

    def as_text(self) -> str:
        return json.dumps(self.payload, indent=2, ensure_ascii=False)


def session_window(backend, runtime: RuntimeSettings) -> int:
    if backend.external:
        return runtime.context_size
    return runtime.context_size // max(1, runtime.parallel_slots)


def plan_request(backend, model_id: str, runtime: RuntimeSettings, generation: GenerationSettings,
                 system: str, user: str, history=(), *, effort="default",
                 writing: WritingMode = WritingMode.DEFAULT) -> RequestPlan:
    """Hold the reply cap fixed for comparable runs. Never shorten required notes or split a pair."""
    window = session_window(backend, runtime)
    if type(window) is not int or not 512 <= window <= 1_048_576:
        raise ValueError("Check tokens per slot. Each session needs at least 512.")
    if type(generation.max_tokens) is not int or generation.max_tokens < 1:
        raise ValueError("Set a positive reply limit.")
    if not user.strip():
        raise ValueError("Type a prompt first.")
    if not model_id or not model_id.strip():
        raise ValueError("No model selected. Reconnect to verify its ID.")

    writing = WritingMode(writing)
    options = writing.options(backend.id, generation.max_tokens)
    if writing is not WritingMode.DEFAULT:
        # Apply before estimating context so the review and the request stay identical.
        system = "\n\n".join(filter(None, (system.strip(), writing.instruction())))
    payload = backend.build_chat_payload(system, user.strip(), generation)
    payload.update(options)
    payload['model'] = model_id
    if backend.id == 'strata' and effort != 'default':
        payload['reasoning_effort'] = effort
    messages = payload['messages']
    used = sum(cost(m['content']) for m in messages)
    margin = max(96, min(1024, window // 20))
    budget = window - generation.max_tokens - margin
    if used > budget:
        raise ValueError(
            f"Session limit {window:,}. Estimated input {used:,}, reserve {margin:,}, "
            f"reply {generation.max_tokens:,}. Reduce Max tokens, shorten the prompt or notes, "
            "or check the session size. No text was cut."
        )
    pairs = []
    for question, answer in reversed(history):
        size = cost(question) + cost(answer)
        if used + size > budget:
            break
        pairs.append((question, answer))
        used += size
    final = messages.pop()
    for question, answer in reversed(pairs):
        messages.extend([dict(role='user', content=question), dict(role='assistant', content=answer)])
    messages.append(final)
    return RequestPlan(payload, window, used, margin, len(pairs), len(history) - len(pairs), writing)
