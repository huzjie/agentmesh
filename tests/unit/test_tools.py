"""Tests for AgentMesh tools."""

import pytest
from agentmesh.tools import ToolRegistry, get_tool_registry


class TestToolRegistry:
    """Test tool registry and built-in tools."""

    def test_registry_initialization(self):
        registry = ToolRegistry()
        tools = registry.list_definitions()
        assert len(tools) >= 8  # At least 8 built-in tools

    def test_get_tool_definition(self):
        registry = ToolRegistry()
        tool = registry.get_definition("read_file")
        assert tool is not None
        assert tool.name == "read_file"
        assert "path" in tool.parameters.get("properties", {})

    def test_get_openai_tools_format(self):
        registry = ToolRegistry()
        tools = registry.get_openai_tools()
        assert len(tools) >= 8
        for tool in tools:
            assert tool["type"] == "function"
            assert "function" in tool
            assert "name" in tool["function"]

    @pytest.mark.asyncio
    async def test_get_current_time(self):
        registry = ToolRegistry()
        result = await registry.execute("get_current_time", {})
        assert result is not None
        assert "T" in result  # ISO format

    @pytest.mark.asyncio
    async def test_parse_json(self):
        registry = ToolRegistry()
        result = await registry.execute("parse_json", {"json_string": '{"key": "value"}'})
        assert result == {"key": "value"}

    @pytest.mark.asyncio
    async def test_list_files(self):
        registry = ToolRegistry()
        result = await registry.execute("list_files", {"path": "."})
        assert result is not None

    @pytest.mark.asyncio
    async def test_execute_python(self):
        registry = ToolRegistry()
        result = await registry.execute("execute_python", {"code": "result = 1 + 1"})
        assert "2" in result or "successfully" in result.lower()

    @pytest.mark.asyncio
    async def test_tool_not_found(self):
        from agentmesh.core.exceptions import ToolExecutionError
        registry = ToolRegistry()
        with pytest.raises(ToolExecutionError):
            await registry.execute("nonexistent_tool", {})

    @pytest.mark.asyncio
    async def test_register_custom_tool(self):
        from agentmesh.core.models import ToolDefinition
        registry = ToolRegistry()

        async def custom_handler(param: str = "default") -> str:
            return f"custom: {param}"

        registry.register(
            ToolDefinition(name="custom_tool", description="A custom tool"),
            custom_handler,
        )
        result = await registry.execute("custom_tool", {"param": "test"})
        assert result == "custom: test"

    def test_global_registry_singleton(self):
        r1 = get_tool_registry()
        r2 = get_tool_registry()
        assert r1 is r2
