import os
import socket
import subprocess
import sys


def test_port_busy_message(tmp_path):
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
    s.bind(("0.0.0.0", 0))
    s.listen()
    port = s.getsockname()[1]
    r = subprocess.run([sys.executable, "-m", "limit_arena.collector", "--home", str(tmp_path),
                        "--ws-port", str(port)], capture_output=True, text=True, encoding="utf-8", timeout=20,
                       env={**os.environ, "PYTHONPATH": "src", "PYTHONIOENCODING": "utf-8"})
    s.close()
    assert r.returncode == 2
    assert "уже занят" in r.stdout and "Traceback" not in r.stdout + r.stderr
