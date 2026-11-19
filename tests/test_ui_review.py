"""Regression tests for the admin UI review (stack agents' findings)."""

import re
import subprocess
from pathlib import Path

import pytest
from fastapi.responses import HTMLResponse
from fastapi.testclient import TestClient

from stack_kit import BridgeConfig, Stack, create_app
from stack_kit.ui import KOMUTA_SETUP_STEPS, UIConfig, mount_ui, safe_next

from .conftest import TOKEN

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "stack_kit" / "ui_assets" / "komuta-ui.css").read_text()


def app_with(**kw):
    stack = Stack("r")
    app = create_app(stack, config=BridgeConfig(token=TOKEN), load_plugins=False)
    mount_ui(app, stack, title="Review", **kw)
    return app


# 1) customisable no-access page -------------------------------------------------------------


def test_default_no_access_page_shows_komuta_steps_and_hint():
    app = app_with(config=UIConfig(auth="komuta"), setup_hint="ai-bot: önce /ui kurulumunu okuyun")
    with TestClient(app) as c:
        r = c.get("/ui/")
        assert r.status_code == 403
        for step in ("girişi açın", "x-komuta-identity", "/health, /bridge/, /mcp, /hook/"):
            assert step in r.text
        assert "ai-bot: önce /ui kurulumunu okuyun" in r.text
        assert len(KOMUTA_SETUP_STEPS) == 3


def test_no_access_page_template_and_callable():
    tpl = "<h1>{{title}}</h1><p>{{message}}</p><i>{{code}}</i><b>{{hint}}</b>"
    app = app_with(config=UIConfig(auth="komuta"), no_access_page=tpl, setup_hint="<script>x</script>")
    with TestClient(app) as c:
        r = c.get("/ui/")
        assert r.status_code == 403 and "<h1>Review</h1>" in r.text and "<i>ui_unauthorized</i>" in r.text
        assert "<script>" not in r.text and "&lt;script&gt;" in r.text
        assert c.get("/ui/api/me").json()["error"]["code"] == "ui_unauthorized"  # API stays JSON

    async def page(request, error):
        return HTMLResponse(f"custom {error.code} {request.url.path}", status_code=error.status)

    with TestClient(app_with(config=UIConfig(auth="komuta"), no_access_page=page)) as c:
        r = c.get("/ui/x.html")
        assert r.status_code == 403 and r.text == "custom ui_unauthorized /ui/x.html"
    with TestClient(app_with(config=UIConfig(auth="komuta"), no_access_page=lambda req, err: "plain")) as c:
        assert c.get("/ui/").text == "plain"


def test_mount_twice_is_refused():
    stack = Stack("t")
    app = create_app(stack, config=BridgeConfig(token=TOKEN), load_plugins=False)
    mount_ui(app, stack, config=UIConfig(auth="off", allow_insecure=True))
    with pytest.raises(RuntimeError, match="already"):
        mount_ui(app, stack, config=UIConfig(auth="off", allow_insecure=True))


# 2, 5, 6) CSS -----------------------------------------------------------------------------------


def test_css_never_hides_content_with_animation_fill():
    assert not re.search(r"animation:[^;]*\bboth\b", CSS)
    enter = re.search(r"@keyframes kui-enter \{([^}]*\}[^}]*)\}", CSS).group(1)
    assert "opacity" not in enter
    block = CSS[CSS.index("@media (prefers-reduced-motion: no-preference)"):]
    assert ".enter {" in block.split("}\n}")[0]
    assert ".enter {" not in CSS[:CSS.index("@media (prefers-reduced-motion: no-preference)")]


def test_css_auth_card_and_visibility_helpers():
    assert "width: min(400px, 100%)" in CSS
    assert "@media (max-width: 360px)" in CSS
    assert "@media (max-width: 860px) { .hide-mobile { display: none !important; } }" in CSS
    assert "@media (min-width: 861px) { .show-mobile { display: none !important; } }" in CSS


# 4) login keeps the target --------------------------------------------------------------------


@pytest.mark.parametrize("value,expected", [
    ("/ui/#/settings", "/ui/#/settings"),
    ("/ui/bots.html?tab=2#/x", "/ui/bots.html?tab=2#/x"),
    ("//evil.example/ui/", "/ui/"),
    ("https://evil.example/ui/", "/ui/"),
    ("/ui/../admin", "/ui/"),
    ("/ui/%2e%2e/x", "/ui/"),
    ("/ui\\\\evil", "/ui/"),
    ("/ui/login", "/ui/"),
    ("/ui/api/me", "/ui/"),
    ("/elsewhere", "/ui/"),
    (None, "/ui/"),
])
def test_safe_next(value, expected):
    assert safe_next(value) == expected


def test_login_redirect_keeps_path_and_hash():
    app = app_with(config=UIConfig(auth="password", password="correct horse battery"))
    with TestClient(app) as c:
        r = c.get("/ui/bots.html?tab=2", follow_redirects=False)
        assert r.headers["location"] == "/ui/login?next=/ui/bots.html%3Ftab%3D2"
        assert c.get("/ui/", follow_redirects=False).headers["location"] == "/ui/login"
        assert 'name="next"' in c.get("/ui/login").text
        r = c.post("/ui/login", json={"password": "correct horse battery", "next": "/ui/#/settings"})
        assert r.json() == {"ok": True, "next": "/ui/#/settings"}
        r = c.post("/ui/login", json={"password": "correct horse battery", "next": "https://evil.example/"})
        assert r.json()["next"] == "/ui/"
        r = c.post("/ui/login", content=b"password=correct+horse+battery&next=%2Fui%2Fbots.html",
                   headers={"Content-Type": "application/x-www-form-urlencoded"}, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/ui/bots.html"


# 9) sync-kit keeps customised skills ------------------------------------------------------------


def test_sync_kit_keeps_existing_skills(tmp_path):
    custom = tmp_path / ".claude" / "skills" / "add-tool"
    custom.mkdir(parents=True)
    (custom / "SKILL.md").write_text("---\nname: add-tool\n---\nstack-specific section\n")
    same = tmp_path / ".claude" / "skills" / "add-hook"
    same.mkdir(parents=True)
    (same / "SKILL.md").write_text((ROOT / "skills-shared" / "add-hook" / "SKILL.md").read_text())
    r = subprocess.run([str(ROOT / "scripts" / "sync-kit.sh"), str(tmp_path), "--skills"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert (custom / "SKILL.md").read_text().endswith("stack-specific section\n")
    assert (custom / "SKILL.md.kit-new").read_text() == (ROOT / "skills-shared" / "add-tool" / "SKILL.md").read_text()
    assert "WARNING: skill add-tool differs" in r.stderr
    assert "skill add-hook up to date" in r.stdout and not (same / "SKILL.md.kit-new").exists()
    assert (tmp_path / ".claude" / "skills" / "add-ui-page" / "SKILL.md").exists()
    assert (tmp_path / "stack_kit" / "ui_assets" / "komuta-ui.css").exists()
    assert (tmp_path / "stack_kit" / "ui" / "identity.py").exists()


# 8) documented verification path works --------------------------------------------------------


def test_docs_verification_snippet():
    from fastapi import APIRouter, Depends
    from stack_kit.ui import UIUser, current_user

    router = APIRouter()

    @router.get("/bots")
    async def bots(user: UIUser = Depends(current_user)):
        return {"ok": True, "items": ["a"]}

    stack = Stack("v")
    app = create_app(stack, config=BridgeConfig(token=TOKEN), load_plugins=False)
    mount_ui(app, stack, api_router=router, config=UIConfig(auth="off", allow_insecure=True))
    with TestClient(app) as c:
        assert c.get("/ui/api/bots").json() == {"ok": True, "items": ["a"]}
        assert c.get("/ui/api/me").status_code == 200


# root redirect ----------------------------------------------------------------------------------


def test_root_redirects_to_ui_without_auth():
    app = app_with(config=UIConfig(auth="komuta"))
    with TestClient(app) as c:
        for method in ("get", "head"):
            r = getattr(c, method)("/", follow_redirects=False)
            assert r.status_code == 303 and r.headers["location"] == "/ui/"
        assert c.get("/").status_code == 403  # followed: /ui/ does its own identity check
        assert c.get("/health").json()["ok"] is True
        assert c.get("/bridge/manifest").status_code == 401
        assert c.post("/mcp", json={}).status_code == 401
        assert c.post("/hook/x", content=b"{}").status_code == 401
        assert c.get("/nope").status_code == 404


def test_existing_root_route_wins_and_redirect_can_be_disabled():
    from fastapi import APIRouter

    stack = Stack("own")
    app = create_app(stack, config=BridgeConfig(token=TOKEN), load_plugins=False)

    @app.get("/")
    async def home():
        return {"home": True}

    mount_ui(app, stack, config=UIConfig(auth="komuta"))
    with TestClient(app) as c:
        assert c.get("/").json() == {"home": True}

    stack2 = Stack("inc")
    app2 = create_app(stack2, config=BridgeConfig(token=TOKEN), load_plugins=False)
    router = APIRouter()

    @router.get("/")
    async def home2():
        return {"router": True}

    app2.include_router(router)
    mount_ui(app2, stack2, config=UIConfig(auth="komuta"))
    with TestClient(app2) as c:
        assert c.get("/").json() == {"router": True}

    app3 = app_with(config=UIConfig(auth="komuta"), root_redirect=False)
    with TestClient(app3) as c:
        assert c.get("/", follow_redirects=False).status_code == 404
