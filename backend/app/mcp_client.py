"""Standalone MCP diagnostic client.

The web app itself uses backend.app.services.mcp_manager (one shared,
lifespan-managed client). This script remains as a manual smoke test:

    python -m backend.app.mcp_client

It discovers tools dynamically and calls add_numbers - no hard-coded
machine paths (the server is launched with sys.executable).
"""

import asyncio

from backend.app.services.mcp_manager import MCPManager


async def test_mcp():
    manager = MCPManager()
    await manager.start()
    try:
        print("\nAvailable MCP Tools:")
        for tool in manager.tools:
            print("-", tool.name)

        result = await manager.call_tool(
            "add_numbers", arguments={"a": 10, "b": 20}
        )
        print("\nTool Result:")
        print(result.result_text if result.success else f"ERROR: {result.error}")
    finally:
        await manager.stop()


if __name__ == "__main__":
    asyncio.run(test_mcp())
