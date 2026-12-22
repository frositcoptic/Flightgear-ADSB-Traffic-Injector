"""Minimal FlightGear telnet property-tree client.

Enable in FlightGear with:
    --telnet=socket,bi,10,127.0.0.1,5503,tcp
"""

import logging
import socket
import time

LOG = logging.getLogger(__name__)


class FGTelnet:
    def __init__(self, host="127.0.0.1", port=5503, timeout=2.0):
        self.host = host
        self.port = port
        self.timeout = timeout
        self._sock = None
        self._buffer = b""
        self._last_error_log = 0.0

    def connect(self):
        self.close()
        self._sock = socket.create_connection((self.host, self.port), self.timeout)
        self._sock.settimeout(self.timeout)
        self._buffer = b""
        # Drain any initial greeting/prompt so it doesn't pollute the first reply.
        self._drain_prompt()
        LOG.info("Connected to FlightGear telnet at %s:%d", self.host, self.port)

    def close(self):
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        self._buffer = b""

    def _drain_prompt(self):
        """Best-effort drain of a pending prompt/banner (no error if none arrives)."""
        try:
            self._sock.settimeout(0.3)
            chunk = self._sock.recv(4096)
            if chunk:
                self._buffer += chunk
        except (socket.timeout, OSError):
            pass
        finally:
            if self._sock is not None:
                self._sock.settimeout(self.timeout)

    def _recv_some(self, deadline):
        remaining = deadline - time.time()
        if remaining <= 0:
            raise socket.timeout()
        self._sock.settimeout(min(self.timeout, max(0.05, remaining)))
        chunk = self._sock.recv(4096)
        if not chunk:
            raise ConnectionError("FlightGear telnet closed the connection")
        self._buffer += chunk

    def _next_meaningful_line(self, deadline):
        """Return next non-empty, non-prompt line, or None if only prompt seen."""
        while True:
            idx = self._buffer.find(b"\n")
            if idx >= 0:
                raw = self._buffer[:idx]
                self._buffer = self._buffer[idx + 1:]
                line = raw.decode("utf-8", errors="replace").replace("\r", "").strip()
                # Strip prompt prefixes like "/> " or ">"
                while line.startswith("/>") or line.startswith(">"):
                    line = line[2:].strip() if line.startswith("/>") else line[1:].strip()
                if not line or line == "/":
                    continue
                return line

            # No complete line yet. If buffer is just a prompt marker, consume it.
            stripped = self._buffer.replace(b"\r", b"").strip()
            if stripped in (b"", b">", b"/>"):
                if stripped:
                    self._buffer = b""
                self._recv_some(deadline)
                continue

            # Buffer has partial content (possibly "value" without newline followed by no prompt).
            # Try to read more; on timeout return what we have.
            try:
                self._recv_some(deadline)
            except socket.timeout:
                line = self._buffer.decode("utf-8", errors="replace").replace("\r", "").strip()
                self._buffer = b""
                while line.startswith("/>") or line.startswith(">"):
                    line = line[2:].strip() if line.startswith("/>") else line[1:].strip()
                return line or None

    def _command(self, cmd):
        if self._sock is None:
            self.connect()
        try:
            # Discard any stale prompt/data left over from a previous exchange.
            self._buffer = b""
            try:
                self._sock.settimeout(0.05)
                stale = self._sock.recv(4096)
                if stale:
                    # keep it; might contain a prompt before our response
                    self._buffer += stale
            except (socket.timeout, OSError):
                pass
            self._sock.settimeout(self.timeout)

            self._sock.sendall((cmd + "\r\n").encode("ascii"))
            deadline = time.time() + self.timeout
            while True:
                line = self._next_meaningful_line(deadline)
                if line is None:
                    continue
                # FlightGear may echo the command back.
                if line.strip() == cmd.strip():
                    continue
                # Sometimes echo/prompt is merged oddly: "get /foo" or "/> get /foo"
                if line.endswith(cmd.strip()):
                    tail = line[: -len(cmd.strip())].strip()
                    if not tail:
                        continue
                return line
        except (OSError, ConnectionError, UnicodeError) as exc:
            self.close()
            now = time.time()
            if now - self._last_error_log > 10:
                LOG.warning("FlightGear telnet command %r failed: %s", cmd.split()[0], exc)
                self._last_error_log = now
            raise

    def get(self, prop):
        return self._command(f"get {prop}")

    def set(self, prop, value):
        return self._command(f"set {prop} {value}")

    def _parse_value(self, reply, prop=None):
        text = reply.strip()
        # Common FG telnet forms:
        #   51.470000
        #   51.47 (double)
        #   /sim/multiplay/callsign = 'ABC123' (string)
        if prop and "=" in text:
            left, right = text.split("=", 1)
            if left.strip() == prop or left.strip().endswith(prop):
                text = right.strip()
        # quoted string
        if len(text) >= 2 and ((text[0] == "'" and "'" in text[1:]) or (text[0] == '"' and '"' in text[1:])):
            quote = text[0]
            end = text.find(quote, 1)
            if end > 0:
                return text[1:end]
        # value possibly followed by " (type)"
        token = text.split()[0] if text else ""
        if token.startswith("'") and token.endswith("'") and len(token) >= 2:
            return token[1:-1]
        return token

    def get_number(self, prop, default=None):
        try:
            reply = self.get(prop)
            value = self._parse_value(reply, prop)
            return float(value)
        except (ValueError, IndexError, OSError, ConnectionError):
            return default

    def get_string(self, prop, default=""):
        try:
            reply = self.get(prop)
            value = self._parse_value(reply, prop)
            return value
        except (OSError, ConnectionError):
            return default

    def set_string(self, prop, value):
        """Set a property whose value may contain spaces (single-quoted)."""
        safe = str(value).replace("'", "")
        return self.set(prop, f"'{safe}'")
