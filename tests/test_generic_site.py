import unittest
from unittest.mock import MagicMock, patch

from crawler.core.fetcher import FetchResponse, FetchSession, fetch_html
from crawler.sites.generic import build_generic_adapter


class GenericSiteAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.enterContext(patch("crawler.core.http_retry.random.uniform", return_value=0))

    @patch("crawler.core.http_retry.time.sleep")
    @patch("crawler.core.fetcher.urlopen")
    def test_fetch_html_recovers_from_read_timeout(self, mock_urlopen, mock_sleep) -> None:
        response = MagicMock()
        response.headers.get_content_charset.return_value = "utf-8"
        response.read.side_effect = [TimeoutError("read timed out"), b"<html>ok</html>"]
        response.getcode.return_value = 200
        mock_urlopen.return_value.__enter__.return_value = response

        result = fetch_html(FetchSession("ua"), "https://example.com", timeout=5.0)

        self.assertEqual(result, FetchResponse(200, "<html>ok</html>"))
        self.assertEqual(mock_urlopen.call_count, 2)
        self.assertEqual(mock_urlopen.return_value.__exit__.call_count, 2)
        mock_sleep.assert_called_once()

    def test_build_start_urls_encodes_keyword(self) -> None:
        adapter = build_generic_adapter("https://example.com/search?q={keyword}")
        self.assertEqual(
            adapter.build_start_urls("hello world"),
            ["https://example.com/search?q=hello+world"],
        )

    def test_parse_page_extracts_keyword_matches(self) -> None:
        adapter = build_generic_adapter("https://example.com/search?q={keyword}")
        parsed = adapter.parse_page(
            "https://example.com/search?q=apple",
            """
            <html>
              <head>
                <title>Apple Search</title>
                <meta name="description" content="search results">
              </head>
              <body>
                <a href="/item/1">Apple item</a>
                <p>apple pie and Apple juice</p>
              </body>
            </html>
            """,
            "apple",
        )

        self.assertEqual(parsed.title, "Apple Search")
        self.assertEqual(parsed.meta_description, "search results")
        self.assertEqual(parsed.links, ["https://example.com/item/1"])
        self.assertEqual(parsed.matches[0]["count"], 3)


if __name__ == "__main__":
    unittest.main()
