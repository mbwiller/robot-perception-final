"""Run Python inside the open Unreal Editor via the Python plugin's Remote Execution.

Usage (engine python):  python ue_exec.py <script.py>   |   python ue_exec.py -c "<code>"
Requires Project Settings > Plugins > Python > Enable Remote Execution (bound to 127.0.0.1).
When the editor runs ue_tcp_exec_server (the Mac does, from Content/Python/init_unreal.py), that 127.0.0.1 server is
used instead and multicast discovery is skipped.
"""
import json
import os
import socket
import struct
import sys
import time

_DEFAULT_UE_ROOT = "/Applications/UE_5.8" if sys.platform == "darwin" else r"C:\Program Files\Epic Games\UE_5.8"
UE_ROOT = os.environ.get("UE_ROOT", _DEFAULT_UE_ROOT)
sys.path.append(os.path.join(UE_ROOT, "Engine", "Plugins", "Experimental", "PythonScriptPlugin", "Content", "Python"))
import remote_execution as rex  # noqa: E402

TCP_INFO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "RooseveltSearchSim", "Saved", "ue_tcp_exec.json")


def _recv_exact(conn, n):
    buf = b""
    while len(buf) < n:
        part = conn.recv(n - len(buf))
        if not part:
            raise ConnectionError("editor closed the connection")
        buf += part
    return buf


def _run_tcp(code, info):
    with socket.create_connection(("127.0.0.1", info["port"]), timeout=5.0) as conn:
        data = json.dumps({"token": info["token"], "code": code}).encode("utf-8")
        conn.sendall(struct.pack(">I", len(data)) + data)
        conn.settimeout(None)                                           # a command may take minutes (level loads)
        n = struct.unpack(">I", _recv_exact(conn, 4))[0]
        return json.loads(_recv_exact(conn, n).decode("utf-8"))


def run(code, timeout_s=10.0):
    if os.path.exists(TCP_INFO):
        with open(TCP_INFO) as f:
            info = json.load(f)
        try:
            return _run_tcp(code, info)
        except ConnectionRefusedError:
            pass                                                        # stale file from a closed editor: try multicast
    config = rex.RemoteExecutionConfig()
    if sys.platform == "darwin":
        # macOS drops group traffic on a socket bound to 127.0.0.1; the editor's
        # Python > Multicast Bind Address must also be 0.0.0.0 on the Mac.
        config.multicast_bind_address = "0.0.0.0"
    remote = rex.RemoteExecution(config)
    remote.start()
    try:
        deadline = time.time() + timeout_s
        while not remote.remote_nodes and time.time() < deadline:
            time.sleep(0.1)
        if not remote.remote_nodes:
            raise RuntimeError("no Unreal Editor found; is it open with Remote Execution enabled?")
        remote.open_command_connection(remote.remote_nodes[0]["node_id"])
        return remote.run_command(code, unattended=True, exec_mode=rex.MODE_EXEC_FILE)
    finally:
        remote.stop()


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "-c":
        code = sys.argv[2]
    elif len(sys.argv) == 2:
        with open(sys.argv[1], encoding="utf-8") as f:
            code = f.read()
    else:
        print(__doc__)
        return 2
    result = run(code)
    for line in result.get("output", []):
        print(line["output"], end="" if line["output"].endswith("\n") else "\n")
    if not result.get("success"):
        print("ERROR:", result.get("result"), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
