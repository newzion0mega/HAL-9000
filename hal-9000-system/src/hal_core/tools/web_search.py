"""Web Search & Page Reader: self-hosted SearXNG primary + DuckDuckGo automatic fallback."""
from __future__ import annotations

from typing import Any

import httpx
from bs4 import BeautifulSoup

from ..config import SearchConfig


async def search_web(query: str, config: SearchConfig, max_results: int | None = None) -> dict[str, Any]:
    limit = max_results or config.max_results

    # 1. Primary: Self-hosted SearXNG (private, zero API keys)
    if config.searxng_url:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(
                    config.searxng_url.rstrip("/") + "/search",
                    params={"q": query, "format": "json"},
                    headers={"User-Agent": "HAL-9000/1.0"},
                )
                if resp.status_code == 200:
                    data = resp.json()
                    results = [
                        {
                            "title": item.get("title", ""),
                            "url": item.get("url", ""),
                            "snippet": item.get("content", ""),
                        }
                        for item in data.get("results", [])[:limit]
                    ]
                    return {"ok": True, "engine": "searxng", "query": query, "results": results}
        except Exception:
            pass

    # 2. Automatic Fallback: DuckDuckGo HTML endpoint
    if config.fallback_duckduckgo:
        try:
            async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
                resp = await client.post(
                    "https://html.duckduckgo.com/html/",
                    data={"q": query},
                    headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) HAL9000/1.0"},
                )
                resp.raise_for_status()
                soup = BeautifulSoup(resp.text, "html.parser")
                results: list[dict[str, str]] = []
                for block in soup.select(".result")[:limit]:
                    a = block.select_one("a.result__a")
                    snip = block.select_one(".result__snippet")
                    if a:
                        results.append(
                            {
                                "title": a.get_text(" ", strip=True),
                                "url": str(a.get("href", "")),
                                "snippet": snip.get_text(" ", strip=True) if snip else "",
                            }
                        )
                return {"ok": True, "engine": "duckduckgo_fallback", "query": query, "results": results}
        except Exception as exc:
            return {"ok": False, "engine": "none", "query": query, "results": [], "error": str(exc)}

    return {"ok": False, "engine": "none", "query": query, "results": [], "error": "SearXNG unreachable and fallback disabled."}


async def read_webpage(url: str, max_chars: int = 4000) -> dict[str, Any]:
    target = url.strip()
    if not target.startswith(("http://", "https://")):
        target = "https://" + target
    try:
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
            resp = await client.get(target, headers={"User-Agent": "HAL-9000/1.0"})
            resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        for tag in soup(["script", "style", "noscript", "nav", "footer"]):
            tag.decompose()
        title = soup.title.get_text(strip=True) if soup.title else target
        text = " ".join(soup.get_text(" ", strip=True).split())
        return {
            "ok": True,
            "url": target,
            "title": title,
            "content": text[:max_chars],
            "truncated": len(text) > max_chars,
        }
    except Exception as exc:
        return {"ok": False, "url": target, "error": str(exc)}
