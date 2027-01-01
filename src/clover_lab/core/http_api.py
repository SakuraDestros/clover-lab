from __future__ import annotations

import http.client
import json
import math
import threading
import time
import urllib.error
import urllib.request
import urllib.parse
from dataclasses import dataclass
from typing import Callable, Iterator

from clover_lab.core.models import GenerationReport
from clover_lab.core.stream_connection import LocalStreamConnection


@dataclass(slots=True)
class HealthResult:
    http_status: int | None
    state: str
    detail: str = ""


class OpenAICompatibleClient:
    """Small dependency-free HTTP/SSE client used by server-style Clover backends."""

    def __init__(self, api_key: str = "") -> None:
        self.api_key = api_key

        self._active_lock = threading.Lock()
        self._active_cancel: threading.Event | None = None

    def cancel_active(self) -> None:
        # Never close or shut down the worker's socket from the UI thread.
        with self._active_lock:
            if self._active_cancel is not None:
                self._active_cancel.set()

    @staticmethod
    def _target(url):
        p = urllib.parse.urlsplit(url)
        if (p.scheme != 'http' or p.hostname != '127.0.0.1' or p.username is not None
                or p.password is not None or p.query or p.fragment or not p.path.startswith('/')):
            raise ValueError("Clover accepts HTTP on 127.0.0.1 only.")
        return p

    @staticmethod
    def _open(request, timeout):
        OpenAICompatibleClient._target(request.full_url)
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs): return None
        return urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect()).open(request, timeout=timeout)

    def model_rows(self, url, timeout=3.0):
        req = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + (self.api_key or 'no-key')})
        with self._open(req, timeout) as response:
            raw = response.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            raise ValueError('Model list too large.')
        data = json.loads(raw)
        if not isinstance(data, dict) or not isinstance(data.get('data'), list):
            raise ValueError('Invalid /v1/models response')
        return [row for row in data['data'] if isinstance(row, dict)
                and isinstance(row.get('id'), str) and row['id'].strip()
                and len(row['id']) <= 1024 and row['id'].isprintable()]

    def model_ids(self, url, timeout=3.0):
        return list(dict.fromkeys(row['id'] for row in self.model_rows(url, timeout)))

    @staticmethod
    def health(url: str, timeout: float = 0.4) -> HealthResult:
        request = urllib.request.Request(url, method="GET")
        try:
            with OpenAICompatibleClient._open(request, timeout) as response:
                body = response.read(65536).decode("utf-8", errors="replace")
                try:
                    payload = json.loads(body)
                except json.JSONDecodeError:
                    payload = {}
                if not isinstance(payload, dict):
                    return HealthResult(response.status, "error", "Invalid health response")
                state = str(payload.get("status") or "ok")
                return HealthResult(response.status, state, body[:300])
        except urllib.error.HTTPError as exc:
            body = exc.read(4096).decode("utf-8", errors="replace")
            if exc.code == 503:
                return HealthResult(503, "loading", body[:300])
            return HealthResult(exc.code, "error", body[:300])
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            return HealthResult(None, "offline", str(exc))

    @staticmethod
    def fetch_text(url: str, timeout: float = 1.0) -> str:
        request = urllib.request.Request(url, method="GET")
        with OpenAICompatibleClient._open(request, timeout) as response:
            return response.read(1048576).decode("utf-8", errors="replace")

    @staticmethod
    def _sse_json_lines(response) -> Iterator[dict]:
        lines = []
        total = 0
        while True:
            raw = response.readline(262145)
            total += len(raw)
            if len(raw) > 262144 or total > 16_000_000:
                raise RuntimeError("Stream exceeded the safety limit.")
            try:
                line = raw.decode("utf-8").rstrip("\r\n")
            except UnicodeDecodeError as exc:
                raise RuntimeError("Invalid text encoding in stream.") from exc
            if line.startswith("data:"):
                lines.append(line[5:].lstrip())
            elif not line and lines:
                data = "\n".join(lines)
                lines.clear()
                if data.strip() == "[DONE]":
                    return
                try:
                    event = json.loads(data)
                except ValueError as exc:
                    raise RuntimeError("Invalid stream data. Retry the request.") from exc
                if not isinstance(event, dict):
                    raise RuntimeError("Expected one JSON object per stream event.")
                yield event
            if not raw:
                raise RuntimeError("Stream cut short before [DONE]. Draft only.")

    def stream_chat(
        self,
        url: str,
        payload: dict,
        *,
        on_text: Callable[[str], None] | None = None,
        on_reasoning: Callable[[str], None] | None = None,
        stop_event: threading.Event | None = None,
        timeout: float = 120.0,
    ) -> GenerationReport:
        target = self._target(url)
        body = json.dumps(payload, allow_nan=False).encode("utf-8")
        started = time.perf_counter()
        report = GenerationReport()
        first_token_at = None
        text_frames = 0
        expected = payload.get("model")
        output = TextChannels(on_text, on_reasoning)
        verified = bool(expected)
        cancel = threading.Event()

        def cancelled():
            return cancel.is_set() or (stop_event is not None and stop_event.is_set())

        conn = LocalStreamConnection(target.port or 80, timeout, cancelled)
        with self._active_lock:
            if self._active_cancel is not None:
                raise RuntimeError("This Clover client already has a request in progress.")
            self._active_cancel = cancel

        try:
            if cancelled():
                return GenerationReport(stop_reason="cancelled")
            # Direct loopback only. HTTPConnection never follows redirects or uses a proxy.
            conn.connect()
            if cancelled():
                return GenerationReport(stop_reason="cancelled")
            conn.request("POST", target.path, body=body, headers={
                "Content-Type": "application/json",
                "Accept": "text/event-stream",
                "Authorization": "Bearer " + (self.api_key or "no-key"),
            })
            with conn.getresponse() as response:
                if response.status != 200:
                    raise RuntimeError(f"Local server returned HTTP {response.status}. Check the server settings.")
                for event in self._sse_json_lines(response):
                    if cancelled():
                        break
                    if "error" in event:
                        raise RuntimeError("Server returned a stream error. Check the local engine log.")
                    model = event.get("model")
                    if "model" in event:
                        if not isinstance(model, str) or not model or (expected and model != expected):
                            raise RuntimeError("Wrong response model. Check the selected ID and reconnect.")
                        if report.response_model and model != report.response_model:
                            raise RuntimeError("Model changed during generation. Reconnect.")
                        report.response_model = model
                    read_stats(report, event)
                    choices = event.get("choices", [])
                    if choices == []:
                        continue
                    if (not isinstance(choices, list) or len(choices) != 1
                            or not isinstance(choices[0], dict) or choices[0].get("index", 0) != 0
                            or report.stop_reason):
                        raise RuntimeError("Unexpected additional answer or invalid stream choice.")
                    choice = choices[0]
                    delta = choice.get("delta", {})
                    if (not isinstance(delta, dict) or delta.get("role", "assistant") != "assistant"
                            or delta.get("tool_calls") or delta.get("function_call")):
                        raise RuntimeError("This test accepts one text answer only.")
                    content = delta.get("content")
                    reasoning = delta.get("reasoning_content")
                    if reasoning is None:
                        reasoning = delta.get("reasoning")
                    parts = [content, reasoning]
                    if any(v is not None and (not isinstance(v, str) or "\x00" in v) for v in parts):
                        raise RuntimeError("Invalid text in stream.")
                    if content or reasoning:
                        text_frames += 1
                        if model != expected:
                            verified = False
                        if first_token_at is None:
                            first_token_at = time.perf_counter()
                    if reasoning:
                        output.reasoning(reasoning)
                    if content:
                        output.feed(content)
                        if output.has_text and report.first_answer_seconds is None:
                            report.first_answer_seconds = time.perf_counter() - started
                    finish = choice.get("finish_reason")
                    if finish is not None:
                        if finish not in ("stop", "length"):
                            raise RuntimeError("No complete text answer. Check the engine settings.")
                        report.stop_reason = finish
        except (OSError, http.client.HTTPException, RuntimeError):
            if not cancelled():
                raise
        finally:
            try:
                conn.close()
            finally:
                with self._active_lock:
                    self._active_cancel = None

        if cancelled():
            report.stop_reason = "cancelled"
        elif not report.stop_reason:
            raise RuntimeError("Stream ended without a finish reason. Draft only.")
        elif report.stop_reason == "stop":
            if not output.has_text or output.inside or output.pending:
                raise RuntimeError("No complete visible answer. Check reasoning and Max tokens.")
            report.answer_complete = verified and report.response_model == expected

        finished = time.perf_counter()
        report.wall_seconds = finished - started
        if first_token_at is not None:
            report.ttft_seconds = first_token_at - started
        if (text_frames > 1 and report.predicted_tokens_per_second is None and report.completion_tokens
                and first_token_at is not None and finished > first_token_at):
            report.predicted_tokens_per_second = report.completion_tokens / (finished - first_token_at)
            report.speed_estimated = True
        return report


class TextChannels:
    """Keep explicit reasoning and split <think> spans out of the answer and saved chat."""
    def __init__(self, on_text, on_reasoning):
        self.text = on_text or (lambda value: None)
        self.reasoning = on_reasoning or (lambda value: None)
        self.pending = ""
        self.inside = self.has_text = False

    def feed(self, chunk):
        source = self.pending + chunk
        self.pending = ""
        while source:
            if source.startswith("<"):
                head = source[:8].lower()
                if head.startswith("<think>"):
                    if self.inside:
                        raise RuntimeError("Nested reasoning blocks in response.")
                    self.inside = True
                    source = source[7:]
                    continue
                if head.startswith("</think>"):
                    if not self.inside:
                        raise RuntimeError("Unmatched reasoning marker. Draft only.")
                    self.inside = False
                    source = source[8:]
                    continue
                if "<think>".startswith(head) or "</think>".startswith(head):
                    self.pending = source
                    return
            end = source.find("<", 1)
            part, source = (source, "") if end < 0 else (source[:end], source[end:])
            if self.inside:
                self.reasoning(part)
            else:
                self.has_text |= bool(part.strip())
                self.text(part)


def read_stats(report, event):
    if isinstance(event.get('id'), str):
        report.request_id = event["id"]
    usage = event.get("usage")
    if isinstance(usage, dict):
        for name in ("prompt_tokens", "completion_tokens", "total_tokens", "cached_tokens"):
            source = usage.get("prompt_tokens_details") if name == "cached_tokens" else usage
            n = source.get(name) if isinstance(source, dict) else None
            if type(n) is int and 0 <= n <= 100_000_000:
                setattr(report, name, n)
        details = usage.get("completion_tokens_details")
        n = details.get("reasoning_tokens") if isinstance(details, dict) else None
        if type(n) is int and 0 <= n <= 100_000_000:
            report.reasoning_tokens = n
        if (report.reasoning_tokens is not None and report.completion_tokens is not None
                and report.reasoning_tokens > report.completion_tokens):
            report.reasoning_tokens = None
    timings = event.get("timings")
    if isinstance(timings, dict):
        for name in ("prompt", "predicted"):
            rate = timings.get(name + "_per_second")
            if type(rate) in (float, int) and 0 < rate < 1e12 and math.isfinite(rate):
                setattr(report, name + "_tokens_per_second", rate)
