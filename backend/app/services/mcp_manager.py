"""Single, lifespan-managed MCP client for the MyChatGPT MCP server.

Why this exists:
- The app must not spawn a new MCP server process per chat request, and
  must not share one ClientSession across concurrent coroutines (the SDK
  session is not safe for parallel calls). So FastAPI creates exactly one
  stdio MCP client at startup, discovers tools once, and serializes calls
  through an asyncio.Lock. Different users share the *stateless* tool
  server only - no user data or auth context is ever passed to tools.
- Transport is stdio inside the same process/container. The MCP server is
  therefore never exposed on the network at all, authenticated or not;
  only FastAPI's authenticated /api routes are public. This keeps working
  unchanged in the Docker image (same container, sys.executable).

Failure policy: if MCP cannot start or dies, the app keeps running,
``available`` becomes False, and chat honestly reports that MCP/search
tools are unavailable instead of pretending a tool ran.
"""

import asyncio
import logging
import os
import sys
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger("mychatgpt.mcp")

PROJECT_ROOT = Path(__file__).resolve().parents[3]
MCP_SERVER_PATH = PROJECT_ROOT / "backend" / "app" / "mcp_server.py"


@dataclass
class MCPToolInfo:
    name: str
    description: str = ""
    input_schema: dict = field(default_factory=dict)


@dataclass
class MCPToolResult:
    name: str
    arguments: dict
    success: bool
    result_text: str = ""
    error: str | None = None


def _mcp_enabled() -> bool:
    return os.getenv("MCP_ENABLED", "true").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


class MCPManager:
    def __init__(self):
        self.available = False
        self.tools: list[MCPToolInfo] = []
        self._session = None
        self._stack: AsyncExitStack | None = None
        self._lock = asyncio.Lock()
        self._started = False

    # -- lifecycle ------------------------------------------------------
    async def start(self):
        if self._started:
            return
        self._started = True
        if not _mcp_enabled():
            logger.info("MCP disabled by MCP_ENABLED env var.")
            return
        try:
            await self._connect_locked()
        except Exception as exc:  # never crash app startup because of MCP
            logger.warning("MCP server could not start: %s", exc)
            await self._disconnect_locked()
            self.available = False
            self.tools = []

    async def stop(self):
        async with self._lock:
            await self._disconnect_locked()
        self._started = False

    async def _disconnect_locked(self):
        if self._stack is not None:
            try:
                await self._stack.aclose()
            except Exception as exc:
                logger.warning("MCP disconnect failed: %s", exc)
            self._stack = None
        self._session = None
        self.available = False

    async def _connect_locked(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        self._stack = AsyncExitStack()
        env = dict(os.environ)
        existing = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = (
            str(PROJECT_ROOT) + (os.pathsep + existing if existing else "")
        )
        params = StdioServerParameters(
            command=sys.executable,
            args=[str(MCP_SERVER_PATH)],
            cwd=str(PROJECT_ROOT),
            env=env,
        )
        read, write = await self._stack.enter_async_context(stdio_client(params))
        session = await self._stack.enter_async_context(
            ClientSession(read, write)
        )
        await session.initialize()

        listed = await session.list_tools()
        self.tools = [
            MCPToolInfo(
                name=tool.name,
                description=tool.description or "",
                input_schema=dict(tool.inputSchema or {}),
            )
            for tool in listed.tools
        ]
        self._session = session
        self.available = True
        logger.info(
            "MCP connected. Tools: %s", ", ".join(t.name for t in self.tools)
        )

    # -- calls ----------------------------------------------------------
    def tool_names(self) -> list[str]:
        return [t.name for t in self.tools]

    def get_tool(self, name: str) -> MCPToolInfo | None:
        for tool in self.tools:
            if tool.name == name:
                return tool
        return None

    async def call_tool(self, name: str, arguments: dict) -> MCPToolResult:
        arguments = dict(arguments or {})
        if not self.available or self._session is None:
            return MCPToolResult(
                name=name,
                arguments=arguments,
                success=False,
                error="MCP server is unavailable.",
            )

        async with self._lock:
            return await self._call_tool_locked(name, arguments)

    async def _call_tool_locked(self, name: str, arguments: dict) -> MCPToolResult:
        try:
            result = await self._session.call_tool(name, arguments)
        except Exception as exc:
            logger.warning("MCP tool %s failed (%s); restarting MCP once.", name, exc)
            await self._disconnect_locked()
            try:
                await self._connect_locked()
                result = await self._session.call_tool(name, arguments)
            except Exception as retry_exc:
                logger.warning("MCP restart also failed: %s", retry_exc)
                return MCPToolResult(
                    name=name,
                    arguments=arguments,
                    success=False,
                    error=f"MCP tool call failed: {retry_exc}",
                )

        texts = []
        for item in getattr(result, "content", []) or []:
            text = getattr(item, "text", None)
            if text is not None:
                texts.append(str(text))
        result_text = "\n".join(texts).strip()

        if getattr(result, "isError", False):
            return MCPToolResult(
                name=name,
                arguments=arguments,
                success=False,
                result_text=result_text,
                error=result_text or f"MCP tool {name} returned an error.",
            )

        return MCPToolResult(
            name=name,
            arguments=arguments,
            success=True,
            result_text=result_text,
        )


# One process-wide manager, started/stopped by FastAPI's lifespan.
mcp_manager = MCPManager()
