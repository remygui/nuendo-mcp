"""Use the real MCP registry with a fake NeoCP module. Never open MIDI or HTTP."""
import json
import os
import unittest
import mcp.server.mcpserver
from unittest.mock import patch, Mock
from types import ModuleType, SimpleNamespace
import importlib.util
import ast
import inspect
from importlib.metadata import distribution
from functools import lru_cache
from pathlib import Path


@lru_cache
def signatures():
    # Read installed signatures without importing NeoCP or opening MIDI ports.
    source = distribution("neocp").locate_file("neocp/server.py").read_text()
    return {node.name: [a.arg for a in node.args.args + node.args.kwonlyargs]
            for node in ast.parse(source).body if isinstance(node, ast.FunctionDef)}


def load_server(mock_dispatch=True):
    spec = importlib.util.spec_from_file_location("offline_server", Path(__file__).with_name("server.py"))
    mod = importlib.util.module_from_spec(spec)
    neo = ModuleType("neocp")
    tools = {}
    for name, params in signatures().items():
        def stub(**kw):
            raise AssertionError("Unexpected NeoCP call")
        stub.__signature__ = inspect.Signature(
            inspect.Parameter(p, inspect.Parameter.KEYWORD_ONLY) for p in params)
        tools[name] = SimpleNamespace(fn=stub, description="stub")
    neo.server = SimpleNamespace(CubaseBridge=type("OfflineBridge", (), {}), mcp=SimpleNamespace(_tool_manager=SimpleNamespace(_tools=tools)))
    with patch("logging.FileHandler"), patch("logging.basicConfig"), patch.dict("sys.modules", {"neocp": neo, "neocp.server": neo.server}), \
         patch.dict(os.environ, NUENDO_UNIFIED_LOG=os.devnull):
        spec.loader.exec_module(mod)
    if mock_dispatch:
        mod._dispatch = Mock(return_value="sent")
    return mod


class Routing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = load_server()

    def setUp(self):
        self.s.ACCESS = "assist"
        self.s._dispatch.reset_mock()

    def call(self, name, **args):
        return self.s.mcp._tool_manager._tools[name].fn(**args)

    def blocked(self, name, **args):
        self.assertIn("error", json.loads(self.call(name, **args)))
        self.s._dispatch.assert_not_called()

    def test_save(self):
        for copy in (None, False, "false", "true", 1):
            self.blocked("save_project", copy=copy)
        self.assertEqual(self.call("save_project", copy=True, path="test.npr"), "sent")

    def test_mixed(self):
        for name in ("set_send", "nc_set_send"):
            self.blocked(name, level_db=-18, on=True, normalized=0.3)
        self.blocked("set_eq_band", gain_db=0, on=True)
        self.blocked("set_plugin_parameter", display="5.40")
        self.blocked("set_plugin_parameter")

    def test_range(self):
        for v in (-1, True, "0", 1.1, float("nan")):
            self.blocked("nc_set_send", normalized=v)
            self.blocked("set_plugin_parameter", value=v)
        for v in (0, 0.54, 1):
            self.assertEqual(self.call("set_plugin_parameter", value=v), "sent")

    def test_aliases(self):
        self.call("nc_set_send", normalized=0)
        self.s._dispatch.assert_called_with("neocp", "set_send", {"normalized": 0})
        self.call("abi_set_send", track="EDIT_01")
        self.s._dispatch.assert_called_with("reader", "set_send", {"track": "EDIT_01"})

    def test_access(self):
        for mode in ("observe", "typo", ""):
            self.s.ACCESS = mode
            for name, route in self.s.ROUTES["routes"].items():
                if not route["read_only"]:
                    for key in [name, *route.get("aliases", {})]:
                        self.blocked(key)


if __name__ == "__main__":
    unittest.main()
