"""Cancellable loopback POST transport for Clover's synchronous HTTP/SSE worker."""
from __future__ import annotations

import errno
import http.client
import os
import select
import socket
import time
from typing import Callable


# A poll interval is not a network timeout. A silent engine can still use the
# complete idle timeout, and no synthetic timeout reaches HTTP's buffered reader.
_POLL = 0.05
_CONNECTING = {
    errno.EINPROGRESS, errno.EWOULDBLOCK, errno.EALREADY, errno.EINTR,
    getattr(errno, "WSAEWOULDBLOCK", 10035), getattr(errno, "WSAEINPROGRESS", 10036),
    getattr(errno, "WSAEALREADY", 10037),
}


class _StreamSocket(socket.socket):
    """All socket operations, including close, belong to the requesting worker."""

    def __init__(self, cancelled: Callable[[], bool], timeout: float):
        super().__init__(socket.AF_INET, socket.SOCK_STREAM)
        self._cancelled = cancelled
        self._idle = timeout
        self.setblocking(False)

    def _check_stop(self) -> None:
        if self._cancelled():
            raise ConnectionAbortedError("Clover request cancelled")

    def _wait(self, until: float, *, writing: bool = False) -> None:
        readers, writers = ([], [self]) if writing else ([self], [])
        while True:
            self._check_stop()
            remaining = until - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Local engine timed out")
            ready, writable, errors = select.select(
                readers, writers, [self], min(_POLL, remaining))
            self._check_stop()
            if errors:
                code = self.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
                if code:
                    raise OSError(code, os.strerror(code))
                raise ConnectionError("Unexpected local socket condition")
            if ready or writable:
                return

    def open_local(self, port: int) -> None:
        self._check_stop()
        code = self.connect_ex(("127.0.0.1", port))
        if code in _CONNECTING:
            self._wait(time.monotonic() + self._idle, writing=True)
            code = self.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
        if code:
            raise OSError(code, os.strerror(code))
        self.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    def sendall(self, data, flags=0):
        pending = memoryview(data)
        until = time.monotonic() + self._idle
        while pending:
            self._wait(until, writing=True)
            try:
                count = super().send(pending, flags)
            except (BlockingIOError, InterruptedError):
                continue
            if not count:
                raise ConnectionError("Local engine stopped accepting the request")
            pending = pending[count:]

    def recv_into(self, buffer, nbytes=0, flags=0):
        # socket.makefile('rb') reaches this method for the status line, headers,
        # HTTP chunks and body. Never abandon or restart a partial buffered line.
        until = time.monotonic() + self._idle
        while True:
            self._wait(until)
            try:
                return super().recv_into(buffer, nbytes, flags)
            except (BlockingIOError, InterruptedError):
                continue


class LocalStreamConnection(http.client.HTTPConnection):
    """Use the standard HTTP parser with an interruptible, loopback-only socket."""

    def __init__(self, port: int, timeout: float, cancelled: Callable[[], bool]):
        super().__init__("127.0.0.1", port, timeout=timeout)
        self._cancelled = cancelled

    def connect(self) -> None:
        sock = _StreamSocket(self._cancelled, self.timeout)
        try:
            sock.open_local(self.port)
        except BaseException:
            sock.close()
            raise
        self.sock = sock
