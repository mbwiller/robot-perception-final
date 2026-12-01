"""Editor-side Python command server on 127.0.0.1, an alternative to the Python plugin's multicast Remote Execution.

On macOS the plugin's discovery stopped answering mid-session (20 Oct; the editor's own UDP messaging still worked), so
ue_exec.py tries this server first. Start it inside the editor (Content/Python/init_unreal.py does it on the Mac):

    import ue_tcp_exec_server; ue_tcp_exec_server.start()

Protocol: one request per connection, 4-byte big-endian length + UTF-8 JSON {"token", "code"}; the reply has the same
framing and the same shape as remote_execution.run_command: {"success", "result", "output": [{"type", "output"}]}.
The code runs on the game thread from a Slate post-tick callback, in a fresh namespace, with stdout captured. The
token (random, per start) is written next to the port in Saved/ue_tcp_exec.json; only local processes that can read
that file can connect.
"""
import io
import json
import os
import secrets
import socket
import struct
import sys
import traceback

import unreal

PORT = 6776
MIN_TICKS_BETWEEN = 3          # engine ticks between two requests (about 50 ms at 60 fps)
_state = globals().get("_state", {})   # survives importlib.reload, so start() can stop the running server


def _info_path():
    return os.path.join(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_saved_dir()), "ue_tcp_exec.json")


def _recv_exact(conn, n):
    buf = b""
    while len(buf) < n:
        part = conn.recv(n - len(buf))
        if not part:
            raise ConnectionError("client closed")
        buf += part
    return buf


class _Tee(io.TextIOBase):
    """Captures print output for the reply, one entry per line as remote_execution gives it, and still forwards it to
    the editor log."""

    def __init__(self, inner, kind, sink):
        self.inner, self.kind, self.sink, self.buf = inner, kind, sink, ""

    def write(self, s):
        self.buf += s
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            self.sink.append({"type": self.kind, "output": line + "\n"})
        return self.inner.write(s)

    def flush(self):
        self.inner.flush()

    def close_line(self):
        if self.buf:
            self.sink.append({"type": self.kind, "output": self.buf})
            self.buf = ""


def _run(code):
    out = []
    old = sys.stdout, sys.stderr
    tees = _Tee(old[0], "Info", out), _Tee(old[1], "Error", out)
    sys.stdout, sys.stderr = tees
    try:
        exec(compile(code, "<ue_tcp_exec>", "exec"), {"__name__": "__ue_tcp_exec__"})
        ok, result = True, "None"
    except Exception:
        ok, result = False, traceback.format_exc()
    finally:
        sys.stdout, sys.stderr = old
        for t in tees:
            t.close_line()
    return {"success": ok, "result": result, "output": out}


def _tick(_dt):
    """One request per call, and at least MIN_TICKS_BETWEEN engine ticks between requests, as Remote Execution's
    round trips gave: the pipeline relies on ticks between calls (the sky light recaptures after a rig change; a
    level load and a terrain trace need separate calls). Without the gap, night mission views came out lit by the
    previous day rig's sky (20 Oct)."""
    srv = _state.get("server")
    # Not re-entrant: a long blocking call (MetaHuman assembly, cloud requests) pumps Slate ticks from inside the
    # running command. Accepting there raised inside the nested interpreter state and surfaced as a SystemError in
    # the outer call (29 Nov), so ticks that arrive while a command runs do nothing.
    if srv is None or _state.get("busy"):
        return
    _state["idle"] = _state.get("idle", 0) + 1
    if _state["idle"] < MIN_TICKS_BETWEEN:
        return
    try:
        conn, _ = srv.accept()
    except (BlockingIOError, OSError):
        return
    _state["idle"] = 0
    _state["busy"] = True
    try:
        with conn:
            try:
                conn.setblocking(True)
                conn.settimeout(5.0)
                n = struct.unpack(">I", _recv_exact(conn, 4))[0]
                req = json.loads(_recv_exact(conn, n).decode("utf-8"))
                if not secrets.compare_digest(str(req.get("token", "")), _state["token"]):
                    reply = {"success": False, "result": "bad token", "output": []}
                else:
                    reply = _run(req["code"])
                data = json.dumps(reply).encode("utf-8")
                conn.settimeout(None)
                conn.sendall(struct.pack(">I", len(data)) + data)
            except Exception:
                unreal.log_warning("ue_tcp_exec: " + traceback.format_exc())
    finally:
        _state["busy"] = False


def start(port=PORT):
    stop()
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", port))
    srv.listen(4)
    srv.setblocking(False)
    _state.update(server=srv, token=secrets.token_hex(16))
    path = _info_path()
    with open(path, "w") as f:
        json.dump({"port": port, "token": _state["token"], "pid": os.getpid()}, f)
    os.chmod(path, 0o600)
    _state["handle"] = unreal.register_slate_post_tick_callback(_tick)
    unreal.log("ue_tcp_exec: listening on 127.0.0.1:%d (token in %s)" % (port, path))


def stop():
    if "handle" in _state:
        unreal.unregister_slate_post_tick_callback(_state.pop("handle"))
    if _state.get("server") is not None:
        _state.pop("server").close()
