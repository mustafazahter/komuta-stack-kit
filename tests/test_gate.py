"""BridgeGate: per-surface on/off (404 when closed), gate token (hash only), hook secret, CLI, live reload."""

import json
import logging
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from stack_kit import BridgeConfig, BridgeGate, Stack, create_app, hook_signature
from stack_kit.cli import main

from .conftest import TOKEN, build_demo_stack

ROOT = Path(__file__).resolve().parents[1]


def gate_app(tmp_path, default=None, config=None, **kw):
    stack = build_demo_stack()

    @stack.hook("tv")
    def tv(req):
        return "ok"

    gate = BridgeGate(default, path=tmp_path / "bridge-gate.json", **kw)
    app = create_app(stack, config=config or BridgeConfig(token=TOKEN), load_plugins=False, gates=gate)
    return app, gate


AUTH = {"Authorization": f"Bearer {TOKEN}"}
MCP_PING = {"jsonrpc": "2.0", "id": 1, "method": "ping"}


def test_default_is_all_open_backward_compatible(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    app = create_app(build_demo_stack(), config=BridgeConfig(token=TOKEN), load_plugins=False)
    assert app.state.gate.status()["surfaces"] == {"bridge": True, "mcp": True, "hook": True}
    with TestClient(app) as c:
        assert c.get("/bridge/manifest", headers=AUTH).status_code == 200
        assert c.post("/mcp", json=MCP_PING, headers=AUTH).status_code == 200
    assert not (tmp_path / "bridge-gate.json").exists()  # nothing written unless changed


@pytest.mark.parametrize("surface", ["bridge", "mcp", "hook"])
def test_each_surface_closes_with_404(tmp_path, surface):
    app, gate = gate_app(tmp_path, default={surface: False})
    with TestClient(app) as c:
        bridge = [c.get("/bridge/manifest", headers=AUTH), c.post("/bridge/call/demo.echo", json={"args": {"text": "a"}}, headers=AUTH),
                  c.get("/bridge/events", headers=AUTH)]
        mcp = [c.post("/mcp", json=MCP_PING, headers=AUTH), c.get("/mcp"), c.delete("/mcp")]
        hook = [c.post("/hook/tv", content=b"{}", headers=AUTH)]
        groups = {"bridge": bridge, "mcp": mcp, "hook": hook}
        for name, responses in groups.items():
            for r in responses:
                if name == surface:
                    assert r.status_code == 404 and r.json() == c.get("/no-such-route").json(), name
                else:
                    assert r.status_code != 404, name
        assert c.get("/health").status_code == 200
        # closed even without credentials: 404, not 401
        if surface == "bridge":
            assert c.get("/bridge/manifest").status_code == 404
        gate.set(surface, True, actor="test")
        if surface == "bridge":
            assert c.get("/bridge/manifest", headers=AUTH).status_code == 200


def test_gate_token_shown_once_hash_stored_rotation(tmp_path):
    app, gate = gate_app(tmp_path, config=BridgeConfig(token=TOKEN))
    token = gate.rotate_token(actor="t")
    assert len(token) == 48
    raw = (tmp_path / "bridge-gate.json").read_text()
    assert token not in raw and json.loads(raw)["token"]["hash"]
    assert stat.S_IMODE(os.stat(tmp_path / "bridge-gate.json").st_mode) == 0o600
    assert token not in json.dumps(gate.status())
    with TestClient(app) as c:
        assert c.get("/bridge/manifest", headers={"Authorization": f"Bearer {token}"}).status_code == 200
        assert c.get("/bridge/manifest", headers=AUTH).status_code == 200  # env token still valid
        new = gate.rotate_token(actor="t")
        assert c.get("/bridge/manifest", headers={"Authorization": f"Bearer {token}"}).status_code == 401
        assert c.get("/bridge/manifest", headers={"X-Bridge-Token": new}).status_code == 200
        gate.revoke_token(actor="t")
        assert c.get("/bridge/manifest", headers={"X-Bridge-Token": new}).status_code == 401
    assert [a["action"] for a in gate.audit()][:3] == ["token.revoke", "token.rotate", "token.rotate"]


def test_no_random_token_when_all_closed_and_generated_token_superseded(tmp_path, caplog):
    caplog.set_level(logging.WARNING)
    app, gate = gate_app(tmp_path, default={"bridge": False, "mcp": False, "hook": False}, config=BridgeConfig())
    assert app.state.config.token is None and "generated a random token" not in caplog.text
    with TestClient(app) as c:
        gate.set("bridge", True, actor="t")
        assert c.get("/bridge/manifest", headers={"Authorization": "Bearer anything"}).status_code == 401
        token = gate.rotate_token(actor="t")
        assert c.get("/bridge/manifest", headers={"Authorization": f"Bearer {token}"}).status_code == 200

    app2, gate2 = gate_app(tmp_path / "b", config=BridgeConfig())
    generated = app2.state.config.token
    assert app2.state.config.token_generated
    with TestClient(app2) as c:
        assert c.get("/bridge/manifest", headers={"Authorization": f"Bearer {generated}"}).status_code == 200
        gate2.rotate_token(actor="t")  # a gate token supersedes the logged random token
        assert c.get("/bridge/manifest", headers={"Authorization": f"Bearer {generated}"}).status_code == 401


def test_gate_hook_secret_alongside_env(tmp_path):
    app, gate = gate_app(tmp_path, config=BridgeConfig(token=TOKEN, hook_secret="env-hook-secret-123456"))
    secret = gate.rotate_hook_secret(actor="t")
    body = b'{"a":1}'
    with TestClient(app) as c:
        for key in (secret, "env-hook-secret-123456"):
            assert c.post("/hook/tv", content=body, headers={"X-Signature": hook_signature(key, body)}).status_code == 200
        assert c.post("/hook/tv", content=body, headers={"X-Signature": hook_signature("wrong-secret", body)}).status_code == 401
    assert secret not in json.dumps(gate.status())


def test_env_start_values_and_persistence(tmp_path, monkeypatch):
    path = tmp_path / "bridge-gate.json"
    g = BridgeGate(path=path)
    g.set("mcp", False, actor="t")
    assert BridgeGate(path=path).enabled("mcp") is False  # persisted
    monkeypatch.setenv("MCP_ENABLED", "true")
    monkeypatch.setenv("HOOKS_ENABLED", "0")
    g2 = BridgeGate(path=path)
    assert g2.enabled("mcp") is True and g2.sources["mcp"] == "env"
    assert g2.enabled("hook") is False and g2.enabled("bridge") is True
    with pytest.raises(ValueError):
        BridgeGate({"nope": True}, path=path)


def test_cli_changes_apply_live(tmp_path, capsys):
    app, gate = gate_app(tmp_path)
    file = str(tmp_path / "bridge-gate.json")
    with TestClient(app) as c:
        assert c.post("/mcp", json=MCP_PING, headers=AUTH).status_code == 200
        assert main(["--env-file", "/dev/null", "gate", "disable", "mcp", "--file", file]) == 0
        assert c.post("/mcp", json=MCP_PING, headers=AUTH).status_code == 404
        capsys.readouterr()
        assert main(["--env-file", "/dev/null", "gate", "rotate", "--file", file]) == 0
        token = capsys.readouterr().out.strip().splitlines()[-1]
        assert c.get("/bridge/manifest", headers={"Authorization": f"Bearer {token}"}).status_code == 200
        assert main(["--env-file", "/dev/null", "gate", "status", "--file", file]) == 0
        out = capsys.readouterr().out
        assert "mcp     closed" in out and "gate token: set" in out and token not in out
        assert main(["--env-file", "/dev/null", "gate", "enable", "all", "--file", file]) == 0
        assert c.post("/mcp", json=MCP_PING, headers=AUTH).status_code == 200
        assert main(["--env-file", "/dev/null", "gate", "enable", "nope", "--file", file]) == 2


def test_sync_kit_keeps_existing_skills_and_ignores_stack_ui(tmp_path):
    custom = tmp_path / ".claude" / "skills" / "add-tool"
    custom.mkdir(parents=True)
    (custom / "SKILL.md").write_text("---\nname: add-tool\n---\nstack-specific section\n")
    same = tmp_path / ".claude" / "skills" / "add-hook"
    same.mkdir(parents=True)
    (same / "SKILL.md").write_text((ROOT / "skills-shared" / "add-hook" / "SKILL.md").read_text())
    (tmp_path / "stack_ui").mkdir()
    (tmp_path / "stack_ui" / "marker.txt").write_text("keep me")
    r = subprocess.run([str(ROOT / "scripts" / "sync-kit.sh"), str(tmp_path), "--skills"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert (custom / "SKILL.md").read_text().endswith("stack-specific section\n")
    assert (custom / "SKILL.md.kit-new").read_text() == (ROOT / "skills-shared" / "add-tool" / "SKILL.md").read_text()
    assert "WARNING: skill add-tool differs" in r.stderr
    assert "skill add-hook up to date" in r.stdout and not (same / "SKILL.md.kit-new").exists()
    assert (tmp_path / "stack_kit" / "gate.py").exists()
    assert not (tmp_path / "stack_kit" / "ui").exists() and not (tmp_path / "stack_kit" / "ui_assets").exists()
    assert (tmp_path / "stack_ui" / "marker.txt").read_text() == "keep me"
    assert not (tmp_path / ".claude" / "skills" / "add-ui-page").exists()


def test_kit_core_has_no_ui_or_cryptography():
    assert not (ROOT / "stack_kit" / "ui").exists() and not (ROOT / "stack_kit" / "ui_assets").exists()
    for py in (ROOT / "stack_kit").glob("*.py"):
        text = py.read_text()
        assert "cryptography" not in text and "stack_ui" not in text, py.name
    deps = (ROOT / "pyproject.toml").read_text()
    assert "cryptography" not in deps
