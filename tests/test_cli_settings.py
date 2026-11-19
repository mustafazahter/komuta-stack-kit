import os
import subprocess
import sys
from pathlib import Path

import pytest

from stack_kit import env_bool, env_int, env_list, env_str, load_dotenv, redact, secret
from stack_kit.cli import main

ROOT = Path(__file__).resolve().parents[1]


def test_dotenv(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text(
        "# comment\n"
        "A=1\n"
        "export B = two words \n"
        'C="quoted # not comment"\n'
        "D='single'\n"
        "E=value # trailing comment\n"
        'F="line\\nbreak"\n'
        "bad line\n"
        "EXISTING=from-file\n"
    )
    monkeypatch.setenv("EXISTING", "from-env")
    for k in "ABCDEF":
        monkeypatch.delenv(k, raising=False)
    parsed = load_dotenv(f)
    assert os.environ["A"] == "1" and os.environ["B"] == "two words"
    assert os.environ["C"] == "quoted # not comment" and os.environ["D"] == "single"
    assert os.environ["E"] == "value" and os.environ["F"] == "line\nbreak"
    assert os.environ["EXISTING"] == "from-env" and parsed["EXISTING"] == "from-file"
    load_dotenv(f, override=True)
    assert os.environ["EXISTING"] == "from-file"
    assert load_dotenv(tmp_path / "missing.env") == {}


def test_env_helpers(monkeypatch):
    monkeypatch.setenv("X_INT", "42")
    monkeypatch.setenv("X_BAD", "4x")
    monkeypatch.setenv("X_BOOL", "Evet")
    monkeypatch.setenv("X_LIST", " a, ,b ")
    monkeypatch.setenv("X_EMPTY", "  ")
    assert env_int("X_INT", 1) == 42 and env_int("NOPE_X", 7) == 7
    with pytest.raises(ValueError, match="X_BAD"):
        env_int("X_BAD", 0)
    assert env_bool("X_BOOL") is True and env_bool("NOPE_X", True) is True
    monkeypatch.setenv("X_BOOL", "maybe")
    with pytest.raises(ValueError):
        env_bool("X_BOOL")
    assert env_list("X_LIST") == ["a", "b"]
    assert env_str("X_EMPTY", "d") == "d"
    monkeypatch.setenv("X_SECRET", "super-secret-value")
    assert secret("X_SECRET") == "super-secret-value"
    assert redact("x super-secret-value y") == "x *** y"


def test_new_plugin_and_tools_and_call(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(["new-plugin", "weather"]) == 0
    assert (tmp_path / "plugins" / "weather.py").is_file()
    assert main(["new-plugin", "weather"]) == 1  # no overwrite
    assert main(["new-plugin", "Bad-Name"]) == 2
    capsys.readouterr()
    assert main(["tools"]) == 0
    out = capsys.readouterr().out
    assert "weather.hello" in out and "weather.reset" in out and "confirm" in out


def run_cli(*args, env=None, cwd=None):
    full_env = {k: v for k, v in os.environ.items() if k not in ("BRIDGE_TOKEN", "HOOK_SECRET", "TELEGRAM_BOT_TOKEN")}
    full_env.update(env or {})
    full_env["PYTHONPATH"] = str(ROOT)
    return subprocess.run([sys.executable, "-m", "stack_kit", *args], capture_output=True, text=True,
                          env=full_env, cwd=cwd, timeout=60)


def test_cli_call_subprocess(tmp_path):
    assert run_cli("new-plugin", "demo", cwd=tmp_path).returncode == 0
    r = run_cli("call", "demo.hello", '{"who": "Ada"}', cwd=tmp_path)
    assert r.returncode == 0 and "Merhaba Ada!" in r.stdout
    r = run_cli("call", "demo.reset", '{"counter": "c1"}', cwd=tmp_path)
    assert r.returncode == 0 and "needs_confirmation" in r.stdout
    r = run_cli("call", "demo.reset", '{"counter": "c1"}', "--confirmed", cwd=tmp_path)
    assert "needs_confirmation" in r.stdout  # admin scope: two steps by default
    r = run_cli("call", "demo.reset", '{"counter": "c1"}', "--confirmed", cwd=tmp_path,
                env={"BRIDGE_ALLOW_ONESTEP_CONFIRM": "1"})
    assert '"reset": "c1"' in r.stdout
    r = run_cli("call", "demo.hello", "not-json", cwd=tmp_path)
    assert r.returncode == 2


def test_doctor_never_leaks_secrets(tmp_path):
    plugins = tmp_path / "plugins"
    plugins.mkdir()
    (plugins / "ok.py").write_text("from stack_kit import tool\n@tool('ok.x')\ndef x():\n    return 1\n")
    leaky = "LEAKY-hook-secret-987654"
    (plugins / "broken.py").write_text(f"import os\nraise RuntimeError('cannot use ' + os.environ['HOOK_SECRET'])\n")
    secrets = {
        "BRIDGE_TOKEN": "BRIDGE-secret-token-1234567890abcdef",
        "HOOK_SECRET": leaky,
        "TELEGRAM_BOT_TOKEN": "987654:TELEGRAM-secret-ABCDEF",
        "WEBHOOKS_OUT": "https://user:pw-in-url@n8n.example/webhook/abc?key=QUERY-secret|WEBHOOK-secret-xyz",
        "BRIDGES": "mt5=http://mt5:8080|BRIDGES-secret-token-xyz,me=local",
        "ALLOWED_CHAT_IDS": "11,22",
        "BRIDGE_AI_URL": "http://ai-bot:8080",
        "BRIDGE_AI_TOKEN": "SPLIT-bridge-token-abc",
        "WEBHOOKS_OUT_URL": "https://hooks.example/in?token=SPLITQUERY-secret",
        "WEBHOOKS_OUT_SECRET": "SPLIT-webhook-secret-xyz",
    }
    r = run_cli("doctor", env=secrets, cwd=tmp_path)
    out = r.stdout + r.stderr
    assert r.returncode == 1  # broken plugin is a problem
    assert "BRIDGE_TOKEN: set, 36 chars" in out
    assert "plugin broken.py" in out and "ok" in out
    assert "2 target(s)" in out and "https://n8n.example/…" in out and "https://hooks.example/…" in out
    assert "mt5 = http://mt5:8080, token set" in out and "ai = http://ai-bot:8080, token set" in out
    for value in ["BRIDGE-secret", leaky, "TELEGRAM-secret", "WEBHOOK-secret", "QUERY-secret", "pw-in-url",
                  "BRIDGES-secret", "abc?key", "SPLIT-bridge", "SPLITQUERY", "SPLIT-webhook"]:
        assert value not in out, value


def test_doctor_with_dotenv_file(tmp_path):
    (tmp_path / ".env").write_text("BRIDGE_TOKEN=DOTENV-secret-token-abcdefghijkl\n")
    r = run_cli("doctor", cwd=tmp_path)
    assert r.returncode == 0, r.stdout
    assert "BRIDGE_TOKEN: set" in r.stdout and "DOTENV-secret" not in r.stdout


def test_doctor_warns_about_all_interfaces(tmp_path):
    r = run_cli("doctor", cwd=tmp_path)
    assert "HTTP: 0.0.0.0:8080 (all interfaces" in r.stdout and "HTTP_HOST=127.0.0.1" in r.stdout
    r = run_cli("doctor", cwd=tmp_path, env={"HTTP_HOST": "127.0.0.1"})
    assert "[ok] HTTP: 127.0.0.1:8080" in r.stdout


def test_plugin_dedup_hash_not_for_security():
    text = (ROOT / "stack_kit" / "plugins.py").read_text()
    assert "usedforsecurity=False" in text


def test_run_logs_all_interfaces_notice(monkeypatch, caplog):
    import logging

    import uvicorn

    from stack_kit import Stack, run

    calls = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, host, port, **kw: calls.update(host=host, port=port))
    monkeypatch.setenv("BRIDGE_TOKEN", "t" * 32)
    caplog.set_level(logging.INFO)
    run(Stack("r"), dotenv=None)
    assert calls["host"] == "0.0.0.0" and "HTTP_HOST=127.0.0.1" in caplog.text
