
import json
import sys
from pathlib import Path

# Make `backend.app...` importable when this file is launched by path
# (python backend/app/mcp_server.py) from any working directory.
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from mcp.server.fastmcp import FastMCP

from backend.app.services.search_service import (
    SearchUnavailable,
    search_web_results,
)

mcp = FastMCP("MyChatGPT")

@mcp.tool()
def add_numbers(a: int, b: int) -> int:
    """Add two numbers."""
    return a + b


@mcp.tool()
def get_greeting(name: str) -> str:
    """Generate a greeting."""
    return f"Hello {name}! Welcome to MyChatGPT."


@mcp.tool()
def search_web(query: str, max_results: int = 5) -> str:
    """Search the web (free DuckDuckGo search) for current/external information.

    Returns a JSON string: {"query": ..., "provider": "duckduckgo",
    "results": [{"title", "url", "snippet"}, ...]} on success, or
    {"error": ..., "error_type": ..., "results": []} when search fails or
    is rate-limited. Never invent results when an error is returned.
    """
    try:
        results = search_web_results(query, max_results=max_results)
        return json.dumps(
            {
                "query": query,
                "provider": "duckduckgo",
                "results": results,
            },
            ensure_ascii=False,
        )
    except SearchUnavailable as exc:
        return json.dumps(
            {
                "query": query,
                "provider": "duckduckgo",
                "error": str(exc),
                "error_type": exc.error_type,
                "results": [],
            },
            ensure_ascii=False,
        )


if __name__ == "__main__":
    mcp.run(transport="stdio")
