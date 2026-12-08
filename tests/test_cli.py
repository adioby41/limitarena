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


def test_collector_asks_finish_or_sector(tmp_path):
    from limit_arena.collector.__main__ import choose
    answers = iter(["2", "16", "11"])
    args = choose(tmp_path, ask=lambda _: next(answers))
    assert args == ["--type", "field", "--node", "Сектор 11", "--listen", "--results-port", "2011",
                    "--timer-port", "2051", "--ws-port", "8111"]
    assert choose(tmp_path, ask=lambda _: "")[3] == "Сектор 11"          # Enter — как в прошлый раз
    assert choose(tmp_path, ask=lambda _: "1") == ["--type", "finish", "--node", "Фотофиниш"]


def test_collector_rename_is_remembered_for_its_port(tmp_path):
    from limit_arena.collector.app import Collector, Config, saved_name
    col = Collector(Config(home=tmp_path, kind="field", node="Сектор 1", raw=False, announce=False, ws_port=8101))
    assert col.rename("  Длина  мужчины ")
    assert col.cfg.node == "Длина мужчины" and '"node": "Длина мужчины"' in col.snapshot_msg()
    assert saved_name(tmp_path, 8101) == "Длина мужчины" and saved_name(tmp_path, 8102) == ""
