import httpx
import pytest

from app.scraper import ScrapeError, fetch_and_extract_text

SAMPLE_HTML = """
<html>
  <head><style>.hero { color: red; }</style></head>
  <body>
    <nav>Home About Careers</nav>
    <script>var trackingId = 12345;</script>
    <header>Acme Corp</header>
    <main>
      <p>We are hiring aggressively across engineering and GTM as we
      scale into three new markets this year.</p>
    </main>
    <footer>Copyright 2026 Acme Corp. All rights reserved.</footer>
  </body>
</html>
"""


class _FakeResponse:
    def __init__(self, text: str, status_code: int = 200):
        self.text = text
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("error", request=None, response=self)


def test_extracts_main_content_and_strips_noise(monkeypatch):
    def fake_get(url, headers=None, timeout=None, follow_redirects=None):
        return _FakeResponse(SAMPLE_HTML)

    monkeypatch.setattr(httpx, "get", fake_get)

    text = fetch_and_extract_text("https://acme.example.com")

    assert "hiring aggressively" in text.lower()
    assert "copyright" not in text.lower()
    assert "home about careers" not in text.lower()
    assert "trackingid" not in text.lower()


def test_raises_scrape_error_on_http_failure(monkeypatch):
    def fake_get(url, headers=None, timeout=None, follow_redirects=None):
        return _FakeResponse("", status_code=404)

    monkeypatch.setattr(httpx, "get", fake_get)

    with pytest.raises(ScrapeError):
        fetch_and_extract_text("https://doesnotexist.example.com")


def test_raises_scrape_error_on_empty_page(monkeypatch):
    def fake_get(url, headers=None, timeout=None, follow_redirects=None):
        return _FakeResponse("<html><body></body></html>")

    monkeypatch.setattr(httpx, "get", fake_get)

    with pytest.raises(ScrapeError):
        fetch_and_extract_text("https://blank.example.com")


def test_truncates_long_pages(monkeypatch):
    long_html = "<html><body><p>" + ("word " * 5000) + "</p></body></html>"

    def fake_get(url, headers=None, timeout=None, follow_redirects=None):
        return _FakeResponse(long_html)

    monkeypatch.setattr(httpx, "get", fake_get)

    text = fetch_and_extract_text("https://long.example.com")
    assert len(text) <= 3000
