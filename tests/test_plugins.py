from fastapi.testclient import TestClient

from stack_kit import BridgeConfig, Stack, create_app, load_plugins

from .conftest import TOKEN

GOOD = '''
from stack_kit import tool, hook, emit
from stack_kit.telegram import command

@tool("good.hello", "Says hello")
def hello(name: str = "world") -> str:
    return f"hello {name}"

@hook("good-hook")
def on_hook(req):
    return {"got": req.json()}

@command("hello", help="Selam")
async def hello_cmd(ctx):
    await ctx.reply("hi")
'''

BROKEN_IMPORT = "import this_module_does_not_exist\n"
BROKEN_SYNTAX = "def oops(:\n"
HALF = '''
from stack_kit import tool

@tool("half.first")
def first():
    return 1

raise RuntimeError("boom after registering")
'''
DUPLICATE = '''
from stack_kit import tool

@tool("good.hello")
def again():
    return 2
'''
EXITS = "raise SystemExit(3)\n"


def write_plugins(tmp_path):
    (tmp_path / "a_good.py").write_text(GOOD)
    (tmp_path / "b_import.py").write_text(BROKEN_IMPORT)
    (tmp_path / "c_syntax.py").write_text(BROKEN_SYNTAX)
    (tmp_path / "d_half.py").write_text(HALF)
    (tmp_path / "e_dup.py").write_text(DUPLICATE)
    (tmp_path / "f_exit.py").write_text(EXITS)
    (tmp_path / "_private.py").write_text("raise RuntimeError('must not be imported')\n")
    (tmp_path / "notes.txt").write_text("ignored")


def test_load_plugins_good_and_broken(tmp_path):
    write_plugins(tmp_path)
    stack = Stack("p")
    loaded = load_plugins(stack, tmp_path)
    assert loaded == ["a_good"]
    assert list(stack.tools) == ["good.hello"]  # half.first was rolled back
    assert "good-hook" in stack.hooks and "hello" in stack.commands
    errors = {e["plugin"]: e["error"] for e in stack.plugin_errors}
    assert set(errors) == {"b_import.py", "c_syntax.py", "d_half.py", "e_dup.py", "f_exit.py"}
    assert errors["b_import.py"].startswith("ModuleNotFoundError")
    assert errors["c_syntax.py"].startswith("SyntaxError")
    assert "boom after registering" in errors["d_half.py"]
    assert "already registered" in errors["e_dup.py"]


def test_missing_dir_is_fine(tmp_path):
    assert load_plugins(Stack("p"), tmp_path / "nope") == []


def test_plugins_dir_env(tmp_path, monkeypatch):
    (tmp_path / "x.py").write_text(GOOD)
    monkeypatch.setenv("PLUGINS_DIR", str(tmp_path))
    stack = Stack("p")
    assert load_plugins(stack) == ["x"]


def test_broken_plugins_visible_in_manifest(tmp_path):
    write_plugins(tmp_path)
    stack = Stack("p")
    app = create_app(stack, config=BridgeConfig(token=TOKEN), plugins_dir=str(tmp_path))
    with TestClient(app) as c:
        assert c.get("/health").status_code == 200  # app still up
        m = c.get("/bridge/manifest", headers={"Authorization": f"Bearer {TOKEN}"}).json()
        assert [t["name"] for t in m["tools"]] == ["good.hello"]
        assert {e["plugin"] for e in m["plugin_errors"]} >= {"b_import.py", "c_syntax.py"}
        assert m["commands"] == [{"name": "hello", "help": "Selam"}]
        assert m["hooks"] == ["good-hook"]
        r = c.post("/bridge/call/good.hello", json={"args": {"name": "Ada"}},
                   headers={"Authorization": f"Bearer {TOKEN}"})
        assert r.json() == {"ok": True, "result": "hello Ada"}
