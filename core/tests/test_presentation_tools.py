"""The documentation follows the real MCP tools (13/12/2026): `presentation.tools` may only name tools the server
exposes, and a tool no module presents is reported. Fixtures only: no server start, no import of server.py."""
import json

from walter_platform import registry


def _registry(tmp_path, tools):
    path = tmp_path / "registry.json"
    path.write_text(json.dumps({"version": 1, "modules": [
        {"id": "memory", "presentation": {"tools": tools}},
        {"id": "ops"},
    ]}))
    return path


def _server(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "server.py").write_text(
        "@mcp.tool()\ndef memory_search(q):\n    pass\n\n"
        "@mcp.tool\nasync def memory_view(k):\n    pass\n\n"
        "def helper():\n    pass\n")
    (src / "ports.py").write_text(
        "def register(mcp):\n    @mcp.tool(annotations=None)\n    def walter_call(tool):\n        pass\n")
    return src


def test_static_scan_finds_decorated_tools_only(tmp_path):
    assert registry.mcp_tools(_server(tmp_path)) == {"memory_search", "memory_view", "walter_call"}


def test_missing_and_unpresented_tools_are_reported(tmp_path):
    out = registry.presented_tools_check(_registry(tmp_path, ["memory_search", "memory_gone"]), _server(tmp_path))
    assert out["missing"] == {"memory_gone": ["memory"]}
    assert out["unpresented"] == ["memory_view", "walter_call"]


def test_live_registry_names_only_real_tools():
    out = registry.presented_tools_check()
    assert out["missing"] == {}, out["missing"]
