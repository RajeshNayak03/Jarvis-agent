"""Web search using Tavily. Works without a key at a lower limit."""

import httpx
from pydantic import BaseModel, ConfigDict, Field

from researchai.tools.registry import Tool, ToolError, ToolResult

URL = "https://api.tavily.com/search"
MAX_RESULTS = 3
MAX_RESULT_CHARACTERS = 800
TIMEOUT_SECONDS = 15


class WebSearchArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=2, max_length=200, description="What to search for")


def web_search_tool(api_key: str | None) -> Tool:
    headers = (
        {"Authorization": f"Bearer {api_key}"} if api_key else {"X-Tavily-Access-Mode": "keyless"}
    )

    def search(args: WebSearchArgs) -> ToolResult:
        body = {"query": args.query, "max_results": MAX_RESULTS, "include_published_date": True}
        try:
            response = httpx.post(URL, json=body, headers=headers, timeout=TIMEOUT_SECONDS)
            response.raise_for_status()
            results = response.json()["results"]
        except httpx.HTTPStatusError as error:
            status = error.response.status_code
            if status == 401:
                raise ToolError("The search key was rejected. Check TAVILY_API_KEY in .env.") from error
            if status in (429, 432, 433):  # too fast, plan limit, spending limit
                raise ToolError(
                    "The search limit is reached. Try again later, or add a free TAVILY_API_KEY to .env."
                ) from error
            raise ToolError(f"The search service returned error {status}.") from error
        except httpx.HTTPError as error:
            raise ToolError("Cannot reach the search service. Check the internet connection.") from error
        except (ValueError, KeyError) as error:
            raise ToolError("The search service sent an unexpected reply.") from error

        results = [item for item in results if item["url"].startswith(("https://", "http://"))]
        if not results:
            raise ToolError("No results. Try different words.")
        parts = [
            f"{item['title']}\n"
            f"URL: {item['url']}\n"
            f"Date: {item.get('published_date') or 'unknown'}\n"
            f"{item['content'][:MAX_RESULT_CHARACTERS]}"
            for item in results
        ]
        text = "\n\n".join(f"[{number}] {part}" for number, part in enumerate(parts, 1))
        return ToolResult(text, [item["url"] for item in results], parts)

    return Tool(
        name="web_search",
        description="Searches the web. Use it for news, recent events, and facts you are not sure about.",
        args_model=WebSearchArgs,
        run=search,
        untrusted=True,
    )
