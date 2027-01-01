"""One request per thread. Consume the result only after the worker has exited."""
import threading
from PySide6.QtCore import QThread, Signal
from clover_lab.core.http_api import OpenAICompatibleClient
from clover_lab.core.models import GenerationReport


class GenerationWorker(QThread):
    text_chunk = Signal(str)
    reasoning_chunk = Signal(str)

    def __init__(self, client: OpenAICompatibleClient, url: str, payload: dict) -> None:
        super().__init__()
        self.client, self.url, self.payload = client, url, payload
        self.stop_event = threading.Event()
        self.report = None
        self.error = None

    def run(self) -> None:
        try:
            self.report = self.client.stream_chat(
                self.url, self.payload,
                on_text=self.text_chunk.emit, on_reasoning=self.reasoning_chunk.emit,
                stop_event=self.stop_event,
            )
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__

    def outcome(self):
        # Stop also wins the race between receipt of [DONE] and queued UI completion.
        if self.stop_event.is_set():
            # Keep only client timing, even if Stop raced with an apparently complete stream.
            observed = self.report or GenerationReport()
            return GenerationReport(stop_reason="cancelled",
                                    ttft_seconds=observed.ttft_seconds,
                                    first_answer_seconds=observed.first_answer_seconds,
                                    wall_seconds=observed.wall_seconds), None
        return self.report, self.error

    def cancel(self) -> None:
        self.stop_event.set()
        self.client.cancel_active()


def timing_summary(report):
    fields = []
    if report.ttft_seconds is not None:
        fields.append(f"First token {report.ttft_seconds:.2f}s")
    if report.first_answer_seconds is not None:
        fields.append(f"First answer text {report.first_answer_seconds:.2f}s")
    if report.wall_seconds is not None:
        fields.append(f"Total {report.wall_seconds:.2f}s")
    if report.prompt_tokens_per_second is not None:
        fields.append(f"Prompt {report.prompt_tokens_per_second:.1f} tok/s")
    if report.predicted_tokens_per_second is not None:
        label = "Est. decode" if report.speed_estimated else "Decode"
        fields.append(f"{label} {report.predicted_tokens_per_second:.1f} tok/s")
    if report.completion_tokens is not None:
        fields.append(f"{report.completion_tokens:,} output tokens")
    if report.reasoning_tokens is not None:
        fields.append(f"{report.reasoning_tokens} thinking tokens")
    if report.cached_tokens is not None:
        fields.append(f"{report.cached_tokens:,} cached")
    return "   ·   ".join(fields)


def incomplete_reason(report):
    if report.stop_reason == 'cancelled':
        return "Cancelled"
    if report.stop_reason == 'length':
        return "Token limit reached"
    return "Unverified model ID"
