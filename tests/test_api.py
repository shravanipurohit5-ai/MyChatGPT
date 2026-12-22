"""End-to-end API tests mapping to the project's 10 test cases.

AI generation and MCP tools are stubbed at the orchestrator boundary so
the suite is fast and deterministic; the MCP subprocess discovery/call
and DuckDuckGo parsing are tested for real in dedicated tests.
"""

import asyncio
import base64
import json
import os

import pytest

from conftest import auth_headers, register_and_login, unique_email

from backend.app.services.llm_service import LLMResult
import backend.app.services.chat_orchestrator as orchestrator
from backend.app.services.mcp_manager import MCPToolResult


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------

class StubTool:
    def __init__(self, name):
        self.name = name
        self.description = f"stub {name}"
        self.input_schema = {"type": "object", "properties": {}}


class StubManager:
    """In-process stand-in for the MCP manager (deterministic tools)."""

    available = True

    def __init__(self):
        self.tools = [StubTool("add_numbers"), StubTool("get_greeting"), StubTool("search_web")]

    async def call_tool(self, name, arguments):
        if name == "add_numbers":
            total = int(arguments["a"]) + int(arguments["b"])
            return MCPToolResult(name, arguments, True, str(total))
        if name == "get_greeting":
            return MCPToolResult(
                name, arguments, True,
                f"Hello {arguments.get('name', '')}! Welcome to MyChatGPT.",
            )
        if name == "search_web":
            query = arguments.get("query", "")
            if "fail" in query:
                payload = {
                    "query": query,
                    "provider": "duckduckgo",
                    "error": "DuckDuckGo rate-limited the search.",
                    "error_type": "rate_limited",
                    "results": [],
                }
                return MCPToolResult(name, arguments, True, json.dumps(payload))
            payload = {
                "query": query,
                "provider": "duckduckgo",
                "results": [
                    {
                        "title": "Example Python",
                        "url": "https://example.com/py",
                        "snippet": "An example page about Python.",
                    },
                    {  # invalid scheme must be filtered out downstream
                        "title": "Bad link",
                        "url": "javascript:alert(1)",
                        "snippet": "nope",
                    },
                    {  # duplicate must be deduped
                        "title": "Example Python again",
                        "url": "https://example.com/py",
                        "snippet": "dup",
                    },
                ],
            }
            return MCPToolResult(name, arguments, True, json.dumps(payload))
        return MCPToolResult(name, arguments, False, "", "unknown tool")


@pytest.fixture()
def fake_ai(monkeypatch):
    """Replace the provider call inside the orchestrator.

    The fake 'model' answers from the tool-context block when one is
    present, exactly like a real model consuming injected tool results.
    Captured calls are available as fake_ai["calls"].
    """
    calls = []

    async def fake_generate_reply(messages, provider=None, model=None, **kwargs):
        calls.append(messages)
        last_user = messages[-1]["content"] or ""
        if "[add_numbers]" in last_user and "42" in last_user:
            answer = "17 + 25 = 42."
        elif "External search is unavailable/failed" in last_user:
            answer = "External search is unavailable right now, so I cannot verify current information."
        elif "External search is unavailable right now (no search tool" in last_user:
            answer = "External search is unavailable right now."
        elif "[search_web]" in last_user and "example.com/py" in last_user:
            answer = "Based on the search results, see [Example Python](https://example.com/py)."
        elif messages[-1].get("image_data_url"):
            answer = "I can see the image: it is a small test picture."
        else:
            first_line = last_user.splitlines()[0][:80] if last_user else ""
            answer = f"Fake answer to: {first_line}"
        return LLMResult(
            answer=answer,
            provider=provider or "ollama",
            model=model or "fake-model",
        )

    monkeypatch.setattr(orchestrator, "generate_reply", fake_generate_reply)
    monkeypatch.setattr(orchestrator, "mcp_manager", StubManager())
    return {"calls": calls}


# ---------------------------------------------------------------------------
# Test cases 1-2: registration / login / duplicate / session cookie
# ---------------------------------------------------------------------------

def test_register_login_me_and_duplicate(client):
    email = unique_email("CaseSensitive")
    resp = client.post(
        "/api/register",
        json={"name": "Case User", "email": email, "password": "password123"},
    )
    assert resp.status_code == 200, resp.text

    # Duplicate registration (even with different email casing) -> 409.
    resp = client.post(
        "/api/register",
        json={"name": "Copy", "email": email.lower(), "password": "password123"},
    )
    assert resp.status_code == 409

    # Wrong password -> 401 with a generic message (no user enumeration).
    resp = client.post(
        "/api/login", json={"email": email, "password": "wrongpass1"}
    )
    assert resp.status_code == 401
    assert resp.json()["detail"] == "Invalid email or password"

    resp = client.post(
        "/api/login", json={"email": email, "password": "password123"}
    )
    assert resp.status_code == 200, resp.text
    assert "HttpOnly" in resp.headers.get("set-cookie", "")
    token = resp.json()["access_token"]

    resp = client.get("/api/me", headers=auth_headers(token))
    assert resp.status_code == 200
    assert resp.json()["email"] == email.lower()


def test_protected_endpoints_require_auth_and_cookie_works(client):
    assert client.get("/api/conversations").status_code == 401
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/models").status_code == 401
    assert client.post("/api/chat", json={"message": "hi"}).status_code == 401

    token, _user, _email, _pw = register_and_login(client, "cookie")
    # Fresh login sets the cookie on this client; /me without a header works.
    resp = client.get("/api/me")
    assert resp.status_code == 200

    # Logout clears the cookie; unauthenticated access is refused again.
    resp = client.post("/api/logout", headers=auth_headers(token))
    assert resp.status_code == 200
    assert "access_token" in resp.headers.get("set-cookie", "")
    assert client.get("/api/conversations").status_code == 401


# ---------------------------------------------------------------------------
# Test cases 3-4 + 7 + 9: per-user chat, isolation, history persistence
# ---------------------------------------------------------------------------

def test_two_users_isolated_chats_and_history(client, fake_ai):
    token_a, _ua, _ea, _pa = register_and_login(client, "alice")
    token_b, _ub, _eb, _pb = register_and_login(client, "bob")

    resp_a = client.post(
        "/api/chat",
        json={"message": "What is Python?"},
        headers=auth_headers(token_a),
    )
    assert resp_a.status_code == 200, resp_a.text
    conv_a = resp_a.json()["conversation_id"]
    assert "Python" in resp_a.json()["ai_response"]

    resp_b = client.post(
        "/api/chat",
        json={"message": "Explain AI briefly."},
        headers=auth_headers(token_b),
    )
    assert resp_b.status_code == 200, resp_b.text
    conv_b = resp_b.json()["conversation_id"]
    assert conv_a != conv_b

    # Each user lists only their own conversations.
    list_a = client.get("/api/conversations", headers=auth_headers(token_a)).json()
    assert [c["id"] for c in list_a["conversations"]] == [conv_a]
    list_b = client.get("/api/conversations", headers=auth_headers(token_b)).json()
    assert [c["id"] for c in list_b["conversations"]] == [conv_b]

    # Test case 7: B cannot read/rename/delete A's conversation by ID.
    assert client.get(
        f"/api/conversations/{conv_a}", headers=auth_headers(token_b)
    ).status_code == 404
    assert client.patch(
        f"/api/conversations/{conv_a}/title",
        json={"title": "hacked"},
        headers=auth_headers(token_b),
    ).status_code == 404
    assert client.delete(
        f"/api/conversations/{conv_a}", headers=auth_headers(token_b)
    ).status_code == 404

    # Test case 9: history is still there after re-login (page refresh).
    fresh_token, _u, email_a, pw_a = token_a, None, None, None
    # Re-login as A using the same credentials from registration helper data:
    # (register_and_login already consumed unique emails; use cookie client
    #  login by re-registering is not possible, so verify via stored token
    #  plus a brand-new client session re-fetching history.)
    from fastapi.testclient import TestClient
    from backend.app.main import app

    with TestClient(app) as fresh_client:
        history = fresh_client.get(
            f"/api/conversations/{conv_a}", headers=auth_headers(fresh_token)
        )
    assert history.status_code == 200
    roles = [m["role"] for m in history.json()["messages"]]
    assert roles == ["user", "assistant"]


def test_chat_history_context_is_passed_to_model(client, fake_ai):
    token, _u, _e, _p = register_and_login(client, "context")
    first = client.post(
        "/api/chat",
        json={"message": "My favourite language is Python."},
        headers=auth_headers(token),
    )
    conv_id = first.json()["conversation_id"]

    client.post(
        "/api/chat",
        json={
            "message": "What did I just say my favourite language is?",
            "conversation_id": conv_id,
        },
        headers=auth_headers(token),
    )

    second_call_messages = fake_ai["calls"][-1]
    contents = [m["content"] for m in second_call_messages]
    assert any("favourite language is Python" in c for c in contents)
    assert any(m["role"] == "assistant" for m in second_call_messages)


def test_rename_and_delete_own_conversation(client, fake_ai):
    token, _u, _e, _p = register_and_login(client, "rename")
    resp = client.post(
        "/api/chat", json={"message": "Hello there friend."},
        headers=auth_headers(token),
    )
    conv_id = resp.json()["conversation_id"]

    resp = client.patch(
        f"/api/conversations/{conv_id}/title",
        json={"title": "My Renamed Chat"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200

    resp = client.delete(
        f"/api/conversations/{conv_id}", headers=auth_headers(token)
    )
    assert resp.status_code == 200
    assert client.get(
        f"/api/conversations/{conv_id}", headers=auth_headers(token)
    ).status_code == 404


# ---------------------------------------------------------------------------
# Test case 5: MCP add_numbers through chat; real discovery below
# ---------------------------------------------------------------------------

def test_mcp_add_numbers_via_chat(client, fake_ai):
    token, _u, _e, _p = register_and_login(client, "math")
    resp = client.post(
        "/api/chat",
        json={"message": "What is 17 + 25?"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert "42" in data["ai_response"]
    assert data["tool_activity"][0]["name"] == "add_numbers"
    assert data["tool_activity"][0]["arguments"] == {"a": 17, "b": 25}
    assert data["tool_activity"][0]["status"] == "success"


def test_mcp_discovery_and_call_live(monkeypatch):
    pytest.importorskip("mcp")
    monkeypatch.setenv("MCP_ENABLED", "true")

    from backend.app.services.mcp_manager import MCPManager

    async def main():
        manager = MCPManager()
        await manager.start()
        try:
            names = manager.tool_names()
            assert {"add_numbers", "get_greeting", "search_web"} <= set(names)
            result = await manager.call_tool(
                "add_numbers", {"a": 17, "b": 25}
            )
            assert result.success
            assert result.result_text.strip() == "42"
        finally:
            await manager.stop()

    asyncio.run(main())


# ---------------------------------------------------------------------------
# Test case 6: search -> sources; failures are honest (mocked DuckDuckGo)
# ---------------------------------------------------------------------------

def test_search_intent_returns_sources(client, fake_ai):
    token, _u, _e, _p = register_and_login(client, "searcher")
    resp = client.post(
        "/api/chat",
        json={"message": "Search for Python programming"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["tool_activity"][0]["name"] == "search_web"
    assert data["tool_activity"][0]["status"] == "success"
    # Bad-scheme and duplicate results were filtered out.
    assert [s["url"] for s in data["sources"]] == ["https://example.com/py"]

    # Sources persist in history.
    history = client.get(
        f"/api/conversations/{data['conversation_id']}",
        headers=auth_headers(token),
    ).json()
    assistant = [m for m in history["messages"] if m["role"] == "assistant"][0]
    assert assistant["sources"][0]["url"] == "https://example.com/py"


def test_search_failure_is_honest(client, fake_ai):
    token, _u, _e, _p = register_and_login(client, "unlucky")
    resp = client.post(
        "/api/chat",
        json={"message": "Search for failnews today"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["sources"] == []
    assert data["tool_activity"][0]["status"] == "error"
    assert "unavailable" in data["ai_response"].lower()


def test_search_unavailable_when_mcp_down(client, fake_ai, monkeypatch):
    class DownManager:
        available = False
        tools = []

        async def call_tool(self, name, arguments):  # pragma: no cover
            raise AssertionError("must not be called when MCP is down")

    monkeypatch.setattr(orchestrator, "mcp_manager", DownManager())
    token, _u, _e, _p = register_and_login(client, "offline")
    resp = client.post(
        "/api/chat",
        json={"message": "Search for Python news"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["sources"] == []
    assert data["tool_activity"][0]["status"] == "unavailable"
    assert "unavailable" in data["ai_response"].lower()


def test_duckduckgo_parser_offline():
    from backend.app.services.search_service import parse_search_results

    html = """
    <table>
      <tr class="result-sponsored"><td>
        <a class="result-link" href="https://duckduckgo.com/y.js?ad_domain=x">Ad</a>
      </td></tr>
      <tr><td><a class="result-link"
        href="https://duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fpy&amp;rut=abc">Python</a>
      </td></tr>
      <tr><td class="result-snippet">A language.</td></tr>
      <tr><td><a class="result-link" href="https://python.org/">Python.org</a></td></tr>
      <tr><td class="result-snippet">Home.</td></tr>
    </table>
    """
    results = parse_search_results(html, 5)
    assert [r["url"] for r in results] == [
        "https://example.com/py",
        "https://python.org/",
    ]
    assert results[0]["snippet"] == "A language."


@pytest.mark.skipif(
    os.getenv("RUN_LIVE_SEARCH") != "1",
    reason="live DuckDuckGo check is opt-in (RUN_LIVE_SEARCH=1)",
)
def test_duckduckgo_live_search():
    from backend.app.services.search_service import (
        SearchUnavailable,
        search_web_results,
    )

    try:
        results = search_web_results("Python programming", 3)
    except SearchUnavailable as exc:
        pytest.skip(f"DuckDuckGo unavailable right now: {exc}")
    assert results
    assert all(r["url"].startswith("http") for r in results)


# ---------------------------------------------------------------------------
# Image upload: magic-byte validation, per-user file isolation
# ---------------------------------------------------------------------------

_PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8Xw8AAwMCAO+ip1sAAAAASUVORK5CYII="
)


def test_image_upload_validation_and_file_isolation(client, fake_ai):
    token_a, _ua, _ea, _pa = register_and_login(client, "imgowner")
    token_b, _ub, _eb, _pb = register_and_login(client, "imgother")

    # Fake image bytes with a PNG filename/content-type must be rejected.
    resp = client.post(
        "/api/chat/image",
        files={"image": ("fake.png", b"not an image", "image/png")},
        data={"message": "Describe this"},
        headers=auth_headers(token_a),
    )
    assert resp.status_code == 400

    resp = client.post(
        "/api/chat/image",
        files={"image": ("pixel.png", _PNG_1X1, "image/png")},
        data={"message": "Describe this image"},
        headers=auth_headers(token_a),
    )
    assert resp.status_code == 200, resp.text
    file_id = resp.json()["file_id"]
    assert file_id

    owner_view = client.get(
        f"/api/files/{file_id}", headers=auth_headers(token_a)
    )
    assert owner_view.status_code == 200
    assert owner_view.headers["content-type"].startswith("image/png")

    other_view = client.get(
        f"/api/files/{file_id}", headers=auth_headers(token_b)
    )
    assert other_view.status_code == 404


# ---------------------------------------------------------------------------
# Models / settings / MCP listing / AI Studio / rate limiter unit
# ---------------------------------------------------------------------------

def test_models_endpoint_reports_only_configured(client):
    token, _u, _e, _p = register_and_login(client, "models")
    resp = client.get("/api/models", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    providers = {p["id"]: p for p in resp.json()["providers"]}
    assert set(providers) == {"ollama", "cloudflare", "gemini", "openai"}
    # Test env has no cloud keys and an unreachable Ollama URL.
    assert providers["cloudflare"]["available"] is False
    assert providers["gemini"]["available"] is False
    assert providers["openai"]["available"] is False
    assert providers["ollama"]["available"] is False
    # No secrets leak in the payload.
    assert "key" not in resp.text.lower().replace("configured", "")


def test_user_settings_roundtrip(client):
    token, _u, _e, _p = register_and_login(client, "settings")
    resp = client.put(
        "/api/settings",
        json={"default_provider": "ollama", "default_model": "llama3.2:latest"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    resp = client.get("/api/settings", headers=auth_headers(token))
    assert resp.json()["default_provider"] == "ollama"
    assert resp.json()["default_model"] == "llama3.2:latest"

    resp = client.put(
        "/api/settings",
        json={"default_provider": "not-a-provider"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 422


def test_mcp_tools_endpoint(client):
    token, _u, _e, _p = register_and_login(client, "mcplist")
    resp = client.get("/api/mcp/tools", headers=auth_headers(token))
    assert resp.status_code == 200
    # MCP_ENABLED=false in the test env, so the honest answer is unavailable.
    assert resp.json()["available"] is False
    assert resp.json()["tools"] == []


def test_ai_studio_agents_list(client):
    token, _u, _e, _p = register_and_login(client, "studio")
    resp = client.get("/api/ai-studio/agents", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    ids = [a["id"] for a in resp.json()["agents"]]
    assert "researcher" in ids and "developer" in ids


def test_rate_limiter_unit():
    from backend.app.core.middleware import check_rate_limit

    key = "unit-test-key"
    assert check_rate_limit(key, 2, now=1000.0) is True
    assert check_rate_limit(key, 2, now=1000.0) is True
    assert check_rate_limit(key, 2, now=1000.0) is False
    # After the 60s window slides past, requests are allowed again.
    assert check_rate_limit(key, 2, now=1061.0) is True


def test_provider_resolution():
    from backend.app.services.llm_service import resolve_provider

    # Explicit unknown provider -> 400.
    result = resolve_provider(provider="bogus")
    assert result.error and result.http_status == 400
    # Explicit known-but-unconfigured provider -> 503 (no cloud keys in tests).
    result = resolve_provider(provider="openai")
    assert result.error and result.http_status == 503
    # No choice + nothing configured -> falls back to ollama.
    result = resolve_provider()
    assert result.provider == "ollama"
    assert result.error is None
    # User default wins over env/Cloudflare fallback.
    result = resolve_provider(default_provider="ollama")
    assert result.provider == "ollama"
