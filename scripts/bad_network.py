"""A connection between node and backend that can be made to fail in different ways.

For tests and the integration run only. It listens on this computer alone.
"""

import socket
import threading

MODES = {
    "ok": "passes everything on",
    "refuse": "closes the connection at once",
    "silent": "accepts the request and never answers",
    "lose_answer": "the backend stores the event, but its answer is lost; heartbeats pass",
    "garbage": "answers with something that is not HTTP",
    "portal": "answers like a Wi-Fi login page: 200 and some HTML",
    "redirect": "sends the caller to another address",
    "stranger": "answers like a different web server: 404",
}
_FAKE = {
    "garbage": b"\x00\x01 this is not HTTP\r\n\r\n",
    "portal": b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: 19\r\n\r\n"
              b"<html>Log in</html>",
    "stranger": b"HTTP/1.1 404 Not Found\r\nContent-Type: text/html\r\n"
                b"Content-Length: 9\r\n\r\nNot found",
}


class BadNetwork:
    def __init__(self, target_port, mode="ok", port=0, redirect_to="http://127.0.0.1:9/"):
        self.mode, self.target_port, self.redirect_to = mode, target_port, redirect_to
        self.requests = 0
        self._listener = socket.create_server(("127.0.0.1", port))
        self.port = self._listener.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self._closed = threading.Event()
        threading.Thread(target=self._accept, daemon=True).start()

    def close(self):
        self._closed.set()
        self._listener.close()

    def _accept(self):
        while True:
            try:
                caller, _ = self._listener.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(caller, self.mode), daemon=True).start()

    def _serve(self, caller, mode):
        with caller:
            try:
                self.requests += 1
                if mode == "refuse":
                    return
                request = self._read_request(caller)
                if mode == "silent":
                    self._closed.wait(30)
                elif mode == "redirect":
                    caller.sendall(f"HTTP/1.1 302 Found\r\nLocation: {self.redirect_to}\r\n"
                                   "Content-Length: 0\r\n\r\n".encode())
                elif mode in _FAKE:
                    caller.sendall(_FAKE[mode])
                else:
                    answer = self._forward(request)
                    if mode == "ok" or b"/heartbeat " in request.split(b"\r\n")[0]:
                        caller.sendall(answer)
            except OSError:
                pass  # either side went away, which is the point

    def _forward(self, request):
        with socket.create_connection(("127.0.0.1", self.target_port), timeout=10) as backend:
            backend.sendall(request)
            parts = []
            while part := backend.recv(65536):
                parts.append(part)
            return b"".join(parts)

    @staticmethod
    def _read_request(caller):
        """The whole request. The node closes each connection after one."""
        data = b""
        while b"\r\n\r\n" not in data:
            part = caller.recv(65536)
            if not part:
                raise OSError("caller went away")
            data += part
        head, _, body = data.partition(b"\r\n\r\n")
        length = next((int(line.split(b":")[1]) for line in head.split(b"\r\n")
                       if line.lower().startswith(b"content-length:")), 0)
        while len(body) < length:
            part = caller.recv(65536)
            if not part:
                raise OSError("caller went away")
            body += part
        return head + b"\r\n\r\n" + body
