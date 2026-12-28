"""These tests use prepared replies, so they need no internet and spend no search credits."""

import httpx
import pytest

from researchai.tools.registry import ToolError, ToolRegistry
from researchai.tools.web_search import MAX_RESULT_CHARACTERS, web_search_tool

GOOD = {"title": "News", "url": "https://example.com/a", "content": "x" * 5000, "published_date": "2026-12-01"}
UNDATED = {"title": "Old", "url": "https://example.com/b", "content": "text", "published_date": None}
UNSAFE = {"title": "Bad", "url": "javascript:alert(1)", "content": "text"}


def search(monkeypatch, reply, api_key=None):
    """Run the tool while pretending the search service gave this reply."""
    sent = {}

    def post(url, **options):
        sent.update(options)
        if isinstance(reply, Exception):
            raise reply
        reply.request = httpx.Request("POST", url)
        return reply

    monkeypatch.setattr(httpx, "post", post)
    tool, args = ToolRegistry(web_search_tool(api_key)).prepare("web_search", {"query": "AI news"})
    return tool.run(args), sent


def test_results_keep_url_and_date(monkeypatch):
    result, _ = search(monkeypatch, httpx.Response(200, json={"results": [GOOD, UNDATED, UNSAFE]}))
    assert "[1] News\nURL: https://example.com/a\nDate: 2026-12-01" in result.text
    assert "Date: unknown" in result.text
    assert result.sources == ["https://example.com/a", "https://example.com/b"]
    assert result.text.count("x" * MAX_RESULT_CHARACTERS) == 1
    assert "x" * (MAX_RESULT_CHARACTERS + 1) not in result.text


@pytest.mark.parametrize(
    ("key", "header"),
    [("dummy", ("Authorization", "Bearer dummy")), (None, ("X-Tavily-Access-Mode", "keyless"))],
)
def test_key_is_optional(monkeypatch, key, header):
    _, sent = search(monkeypatch, httpx.Response(200, json={"results": [GOOD]}), key)
    assert sent["headers"] == dict([header])


@pytest.mark.parametrize(
    ("reply", "message"),
    [
        (httpx.Response(200, json={"results": []}), "No results"),
        (httpx.Response(401), "key was rejected"),
        (httpx.Response(429), "limit is reached"),
        (httpx.Response(500), "error 500"),
        (httpx.Response(200, text="<html>"), "unexpected reply"),
        (httpx.Response(200, json={}), "unexpected reply"),
        (httpx.ConnectError("offline"), "Cannot reach"),
        (httpx.ReadTimeout("slow"), "Cannot reach"),
    ],
)
def test_problems_are_explained(monkeypatch, reply, message):
    with pytest.raises(ToolError, match=message):
        search(monkeypatch, reply)
