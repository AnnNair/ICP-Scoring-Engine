"""
Lightweight web scraping utility.

Given a company URL, fetches the page and extracts clean, visible text —
stripping scripts, styles, nav bars, and footers, which are mostly noise
for LLM qualification purposes. This is what backs `scrape_url` on a
RawLeadPayload when a lead source hands us a domain instead of
pre-scraped text.

Kept deliberately simple (no JS rendering, no pagination/crawling) since
the goal is a single "about us" style page, not a full crawler.
"""

from __future__ import annotations

import re

import httpx
from bs4 import BeautifulSoup

USER_AGENT = (
    "Mozilla/5.0 (compatible; ICP-Scoring-Engine/1.0; "
    "+https://github.com/) lead-enrichment-bot"
)

# Keep the extracted text short — this feeds directly into the LLM prompt,
# and a full page can easily be 50k+ characters of mostly irrelevant text.
MAX_CHARS = 3000

NOISE_TAGS = ["script", "style", "nav", "footer", "noscript", "svg", "header", "form"]


class ScrapeError(Exception):
    """Raised when a URL can't be fetched or has no usable text content."""


def fetch_and_extract_text(url: str, timeout: float = 10.0) -> str:
    """
    Fetch `url` and return cleaned, truncated visible text.

    Raises ScrapeError on network failures, non-2xx responses, or if the
    page yields no usable text — callers should surface this clearly
    rather than silently proceeding with empty qualification input.
    """
    try:
        resp = httpx.get(
            url,
            headers={"User-Agent": USER_AGENT},
            timeout=timeout,
            follow_redirects=True,
        )
        resp.raise_for_status()
    except httpx.HTTPError as exc:
        raise ScrapeError(f"Failed to fetch {url}: {exc}") from exc

    soup = BeautifulSoup(resp.text, "html.parser")
    for tag in soup(NOISE_TAGS):
        tag.decompose()

    text = soup.get_text(separator=" ")
    text = re.sub(r"\s+", " ", text).strip()

    if not text:
        raise ScrapeError(f"No usable text content extracted from {url}")

    return text[:MAX_CHARS]
