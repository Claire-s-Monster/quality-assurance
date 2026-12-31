#!/usr/bin/env python3
"""
Test suite to verify lean server schema alignment with actual function implementations.

This test ensures that:
1. All tools in the lean server registry exist in the main server
2. Schema properties match function parameter names
3. Tools are registered on the app and the module-level functions are callable
4. Server.py function calls match adapter signatures

Run with: pixi run python -m pytest tests/test_lean_server_schema_alignment.py -v
"""

import inspect
import sys
from pathlib import Path
from typing import Dict, Any, Set

import pytest

from tests._fastmcp_tools import _run_sync, list_tool_names

# Add source paths
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))


class TestLeanServerSchemaAlignment:
    """Test that lean server schemas match actual function signatures."""

    @pytest.fixture
    def lean_server_registry(self, tmp_path) -> Dict[str, Dict[str, Any]]:
        """Get the lean server tool registry."""
        from quality_assurance.lean_server import QualityAssuranceLeanMCP

        lean_mcp = QualityAssuranceLeanMCP(working_dir=str(tmp_path))
        return lean_mcp.tool_registry

    @pytest.fixture
    def main_server_module(self):
        """Get the main server module."""
        from quality_assurance import server as main_server

        return main_server

    def _get_function_parameters(self, func) -> Set[str]:
        """Extract parameter names from a function signature."""
        sig = inspect.signature(func)
        # Exclude 'self' for methods
        return {name for name in sig.parameters.keys() if name != "self"}

    def _get_schema_properties(self, schema: Dict[str, Any]) -> Set[str]:
        """Extract property names from a JSON schema."""
        if "properties" in schema:
            return set(schema["properties"].keys())
        return set()

    def test_pixi_aware_registry_description_mentions_gate_verdict(
        self, lean_server_registry
    ):
        """Clients discover the tool via the registry; it must point at gate_verdict."""
        entry = lean_server_registry["quality_execute_pixi_aware_assessment"]
        assert "gate_verdict" in entry["description"]

    def test_all_registry_tools_exist_in_server(
        self, lean_server_registry, main_server_module
    ):
        """Verify all tools in registry exist in main server."""
        missing_tools = []

        for tool_name in lean_server_registry.keys():
            if not hasattr(main_server_module, tool_name):
                missing_tools.append(tool_name)

        assert not missing_tools, f"Tools missing from main server: {missing_tools}"

    def test_all_tools_are_registered_with_schema(
        self, lean_server_registry, main_server_module
    ):
        """Verify all tools are registered on the app with a callable fn and schema."""
        app = main_server_module.app
        registered = set(list_tool_names(app))

        not_registered = []
        not_callable = []
        missing_schema = []
        wrong_schema = []

        for tool_name in lean_server_registry.keys():
            if hasattr(main_server_module, tool_name):
                if tool_name not in registered:
                    not_registered.append(tool_name)
                    continue
                tool = _run_sync(lambda n=tool_name: app.get_tool(n))
                if not callable(tool.fn):
                    not_callable.append(tool_name)
                if not isinstance(tool.parameters, dict) or not tool.parameters:
                    missing_schema.append(tool_name)
                else:
                    app_props = set(tool.parameters.get("properties", {}))
                    func_params = self._get_function_parameters(
                        getattr(main_server_module, tool_name)
                    )
                    if app_props != func_params:
                        wrong_schema.append(
                            f"{tool_name}: app={sorted(app_props)} "
                            f"fn={sorted(func_params)}"
                        )

        assert not wrong_schema, f"App schema != function params: {wrong_schema}"
        assert not not_registered, f"Not registered on app: {not_registered}"
        assert not not_callable, f"Not callable: {not_callable}"
        assert not missing_schema, f"Missing parameters schema: {missing_schema}"

    FULL_SERVER_TOOLS = frozenset(
        {
            "quality_execute_lint_assessment",
            "quality_execute_typecheck_assessment",
            "quality_execute_security_scan",
            "quality_execute_complexity_analysis",
            "quality_execute_comprehensive_suite",
            "quality_calculate_quality_score",
            "quality_generate_recommendations",
            "quality_detect_quality_patterns",
            "quality_prioritize_issues",
            "quality_establish_baseline",
            "quality_compare_against_baseline",
            "quality_analyze_trends",
            "quality_apply_automated_fixes",
            "quality_generate_comprehensive_report",
            "quality_execute_pixi_aware_assessment",
            "quality_optimize_pixi_environment",
            "quality_generate_pixi_tasks",
            "quality_validate_pixi_integration",
            "quality_health_check",
            "quality_get_server_info",
            "quality_get_system_health",
        }
    )
    LEAN_SERVER_TOOLS = frozenset({"discover_tools", "get_tool_spec", "execute_tool"})

    @staticmethod
    def _assert_exact_tools(app, expected: frozenset) -> None:
        assert set(list_tool_names(app)) == expected
        empty = [
            name
            for name in expected
            if not _run_sync(lambda n=name: app.get_tool(n)).parameters
        ]
        assert not empty, f"Empty parameter schemas: {empty}"

    def test_full_server_wire_tool_names(self, main_server_module):
        """The full server exposes exactly the expected wire tools."""
        self._assert_exact_tools(main_server_module.app, self.FULL_SERVER_TOOLS)

    def test_lean_server_wire_tool_names(self, tmp_path):
        """The lean server exposes exactly the three meta-tools."""
        from quality_assurance.lean_server import QualityAssuranceLeanMCP

        lean_mcp = QualityAssuranceLeanMCP(working_dir=str(tmp_path))
        self._assert_exact_tools(lean_mcp.app, self.LEAN_SERVER_TOOLS)

    def test_module_tool_attributes_are_callable(
        self, lean_server_registry, main_server_module
    ):
        """Verify the decorated module attributes are plain callables."""
        not_callable = [
            tool_name
            for tool_name in lean_server_registry.keys()
            if hasattr(main_server_module, tool_name)
            and not callable(getattr(main_server_module, tool_name))
        ]

        assert not not_callable, f"Not callable: {not_callable}"

    def test_schema_properties_match_function_params(
        self, lean_server_registry, main_server_module
    ):
        """Verify schema properties match function parameter names."""
        mismatches = []

        for tool_name, tool_info in lean_server_registry.items():
            if not hasattr(main_server_module, tool_name):
                continue

            tool_fn = getattr(main_server_module, tool_name)

            # Get schema properties
            schema_props = self._get_schema_properties(tool_info.get("schema", {}))

            # Get function parameters
            func_params = self._get_function_parameters(tool_fn)

            # Find mismatches
            in_schema_not_func = schema_props - func_params
            in_func_not_schema = func_params - schema_props

            if in_schema_not_func or in_func_not_schema:
                mismatches.append(
                    {
                        "tool": tool_name,
                        "in_schema_not_function": list(in_schema_not_func),
                        "in_function_not_schema": list(in_func_not_schema),
                        "schema_properties": list(schema_props),
                        "function_parameters": list(func_params),
                    }
                )

        if mismatches:
            report = "\n\nSchema/Function Parameter Mismatches:\n"
            report += "=" * 60 + "\n"
            for m in mismatches:
                report += f"\nTool: {m['tool']}\n"
                report += f"  Schema properties:    {m['schema_properties']}\n"
                report += f"  Function parameters:  {m['function_parameters']}\n"
                if m["in_schema_not_function"]:
                    report += f"  ❌ In schema but NOT in function: {m['in_schema_not_function']}\n"
                if m["in_function_not_schema"]:
                    report += f"  ⚠️  In function but NOT in schema: {m['in_function_not_schema']}\n"

            pytest.fail(report)

    def test_execute_tool_invocation_pattern(
        self, lean_server_registry, main_server_module, monkeypatch, tmp_path
    ):
        """_dispatch_tool calls the plain module function and wraps its result."""
        from quality_assurance.lean_server import QualityAssuranceLeanMCP

        missing = [
            n for n in lean_server_registry if not hasattr(main_server_module, n)
        ]
        assert not missing, f"Not found in server: {missing}"

        tool_name = next(iter(lean_server_registry))
        calls = []

        def fake_tool(**kwargs):
            calls.append(kwargs)
            return {"status": "healthy", "marker": "dispatched"}

        monkeypatch.setattr(main_server_module, tool_name, fake_tool)
        lean_mcp = QualityAssuranceLeanMCP(working_dir=str(tmp_path))
        envelope = lean_mcp._dispatch_tool(tool_name, {"x": 1})

        assert calls == [{"x": 1}]
        assert envelope == {
            "tool": tool_name,
            "status": "success",
            "result": {"status": "healthy", "marker": "dispatched"},
        }


class TestSchemaAlignmentReport:
    """Generate a detailed alignment report."""

    def test_generate_alignment_report(self, capsys, tmp_path):
        """Generate and print a complete alignment report."""
        from quality_assurance.lean_server import QualityAssuranceLeanMCP
        from quality_assurance import server as main_server

        lean_mcp = QualityAssuranceLeanMCP(working_dir=str(tmp_path))
        registry = lean_mcp.tool_registry

        print("\n" + "=" * 80)
        print("LEAN SERVER SCHEMA ALIGNMENT REPORT")
        print("=" * 80)

        all_passed = True

        for tool_name, tool_info in sorted(registry.items()):
            schema_props = set(tool_info.get("schema", {}).get("properties", {}).keys())

            if not hasattr(main_server, tool_name):
                print(f"\n❌ {tool_name}")
                print("   ERROR: Tool not found in main server!")
                all_passed = False
                continue

            tool_fn = getattr(main_server, tool_name)

            if not callable(tool_fn):
                print(f"\n❌ {tool_name}")
                print("   ERROR: Not callable")
                all_passed = False
                continue

            sig = inspect.signature(tool_fn)
            func_params = {n for n in sig.parameters.keys() if n != "self"}

            in_schema_not_func = schema_props - func_params
            in_func_not_schema = func_params - schema_props

            if in_schema_not_func or in_func_not_schema:
                print(f"\n❌ {tool_name}")
                print(f"   Schema:   {sorted(schema_props)}")
                print(f"   Function: {sorted(func_params)}")
                if in_schema_not_func:
                    print(
                        f"   ⛔ Schema declares but function doesn't accept: {in_schema_not_func}"
                    )
                if in_func_not_schema:
                    print(
                        f"   ⚠️  Function accepts but schema doesn't declare: {in_func_not_schema}"
                    )
                all_passed = False
            else:
                print(f"\n✅ {tool_name}")
                print(f"   Parameters: {sorted(schema_props)}")

        print("\n" + "=" * 80)
        if all_passed:
            print("✅ ALL TOOLS ALIGNED")
        else:
            print("❌ SOME TOOLS HAVE MISMATCHES - FIX REQUIRED")
        print("=" * 80 + "\n")

        # This test always passes - it's for reporting only
        # The actual assertions are in other tests


class TestAdapterAlignment:
    """Test that server.py function calls match adapter signatures."""

    # Map server function names to adapter method names
    SERVER_TO_ADAPTER_MAP = {
        "quality_execute_lint_assessment": "execute_lint_assessment",
        "quality_execute_typecheck_assessment": "execute_typecheck_assessment",
        "quality_execute_security_scan": "execute_security_scan",
        "quality_execute_complexity_analysis": "execute_complexity_analysis",
    }

    def test_adapter_methods_exist(self):
        """Verify all mapped adapter methods exist."""
        from adapters.quality_tool_execution import QualityToolExecutionAdapter

        missing = []
        for server_func, adapter_method in self.SERVER_TO_ADAPTER_MAP.items():
            if not hasattr(QualityToolExecutionAdapter, adapter_method):
                missing.append(f"{server_func} -> {adapter_method}")

        assert not missing, f"Missing adapter methods: {missing}"

    def test_adapter_signatures_accept_required_params(self):
        """Verify adapter methods accept all params that server.py passes."""
        from adapters.quality_tool_execution import QualityToolExecutionAdapter
        from quality_assurance import server as main_server

        mismatches = []

        for server_func_name, adapter_method_name in self.SERVER_TO_ADAPTER_MAP.items():
            # Get server function params
            if not hasattr(main_server, server_func_name):
                continue

            # fastmcp 3+/4: the decorated attribute is the plain function
            assert callable(getattr(main_server, server_func_name))

            # Get adapter method params
            adapter_method = getattr(QualityToolExecutionAdapter, adapter_method_name)
            adapter_sig = inspect.signature(adapter_method)
            adapter_params = {n for n in adapter_sig.parameters.keys() if n != "self"}

            # Check key params that server passes are accepted by adapter
            # Note: adapter may have additional params with defaults
            critical_server_params = {"tool", "target_path"}
            missing_in_adapter = critical_server_params - adapter_params

            if missing_in_adapter:
                mismatches.append(
                    {
                        "server_func": server_func_name,
                        "adapter_method": adapter_method_name,
                        "missing": missing_in_adapter,
                    }
                )

        if mismatches:
            msg = "\nAdapter signature mismatches:\n"
            for m in mismatches:
                msg += f"  {m['server_func']} -> {m['adapter_method']}: missing {m['missing']}\n"
            pytest.fail(msg)


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
