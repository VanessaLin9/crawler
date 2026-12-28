import json
import unittest
from email.message import Message
from unittest.mock import MagicMock, call, patch
from urllib.error import HTTPError, URLError

from crawler.core.fetcher import build_session
from crawler.sites.site104 import (
    JOB104_BROWSER_USER_AGENT,
    JOB104_SEARCH_URL,
    OneOhFourJobsAdapter,
    _expand_search_terms,
)


class OneOhFourHttpRetryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.sleep = self.enterContext(patch("crawler.core.http_retry.time.sleep"))
        self.enterContext(patch("crawler.core.http_retry.random.uniform", return_value=0))
        self.urlopen = self.enterContext(patch("crawler.sites.site104.urlopen"))
        self.response = MagicMock()
        self.response.headers.get_content_charset.return_value = "utf-8"
        self.response.getcode.return_value = 200
        self.response.read.return_value = b'{"data": []}'
        self.urlopen.return_value.__enter__.return_value = self.response
        self.adapter = OneOhFourJobsAdapter("backend", per_page=30)
        self.url = self.adapter.build_start_urls("backend")[0] + "&page=2"

    def fetch_page(self):
        return self.adapter.fetch_page(build_session("test"), self.url, timeout=7.5)

    def assert_recovers_after(self, error) -> None:
        self.urlopen.side_effect = [error, self.urlopen.return_value]

        fetched = self.fetch_page()

        self.assertEqual(fetched.status_code, 200)
        self.assertEqual(fetched.text, '{"data": []}')
        self.assertEqual(self.urlopen.call_count, 2)
        self.assertEqual(self.urlopen.call_args_list[0], self.urlopen.call_args_list[1])
        self.sleep.assert_called_once_with(1.0)

    def test_timeout_then_success(self) -> None:
        self.assert_recovers_after(TimeoutError("timed out"))

    def test_503_then_success(self) -> None:
        error = HTTPError(self.url, 503, "Unavailable", {}, None)
        self.addCleanup(error.close)
        self.assert_recovers_after(error)

    def test_url_error_then_success(self) -> None:
        self.assert_recovers_after(URLError("dns failure"))

    def test_429_then_success(self) -> None:
        error = HTTPError(self.url, 429, "Too Many Requests", {"Retry-After": "5"}, None)
        self.addCleanup(error.close)
        self.urlopen.side_effect = [error, self.urlopen.return_value]

        self.assertEqual(self.fetch_page().text, '{"data": []}')

        self.assertEqual(self.urlopen.call_count, 2)
        self.sleep.assert_called_once_with(5.0)

    def test_read_timeout_then_success_closes_each_response(self) -> None:
        self.response.read.side_effect = [TimeoutError("read timed out"), b'{"data": []}']

        self.assertEqual(self.fetch_page().text, '{"data": []}')

        self.assertEqual(self.urlopen.call_count, 2)
        self.assertEqual(self.urlopen.return_value.__exit__.call_count, 2)
        self.sleep.assert_called_once_with(1.0)

    def test_give_up_after_max_attempts_raises_original_final_error(self) -> None:
        for error in (
            TimeoutError("final timeout"),
            URLError("final network error"),
            HTTPError(self.url, 503, "final unavailable", {}, None),
        ):
            with self.subTest(error=error):
                self.urlopen.reset_mock()
                self.sleep.reset_mock()
                self.urlopen.side_effect = [TimeoutError(), URLError("network error"), error]
                if isinstance(error, HTTPError):
                    self.addCleanup(error.close)

                with self.assertRaises(type(error)) as caught:
                    self.fetch_page()

                self.assertIs(caught.exception, error)
                self.assertEqual(self.urlopen.call_count, 3)
                self.assertEqual(self.sleep.call_args_list, [call(1.0), call(2.0)])

    def test_403_and_404_raise_immediately_without_retry(self) -> None:
        for code in (403, 404):
            with self.subTest(code=code):
                self.urlopen.reset_mock()
                error = HTTPError(self.url, code, "Permanent error", {}, None)
                self.addCleanup(error.close)
                self.urlopen.side_effect = error

                with self.assertRaises(HTTPError) as caught:
                    self.fetch_page()

                self.assertIs(caught.exception, error)
                self.urlopen.assert_called_once()
        self.sleep.assert_not_called()

    def test_invalid_json_or_structure_is_not_retried(self) -> None:
        for body, message in (
            (b"<html>Not JSON</html>", "104 search API returned invalid JSON"),
            (b'{"data": {}}', "104 search API expected a data list of job objects"),
        ):
            with self.subTest(body=body):
                self.urlopen.reset_mock()
                self.response.read.return_value = body

                fetched = self.fetch_page()
                with self.assertRaisesRegex(ValueError, message):
                    self.adapter.parse_page(self.url, fetched.text, "backend")

                self.urlopen.assert_called_once()
        self.sleep.assert_not_called()


class OneOhFourSiteAdapterTests(unittest.TestCase):
    def test_build_start_urls_uses_keyword_query(self) -> None:
        adapter = OneOhFourJobsAdapter()
        self.assertEqual(
            adapter.build_start_urls("後端"),
            ["https://www.104.com.tw/jobs/search/?keyword=%E5%BE%8C%E7%AB%AF"],
        )

    def test_expand_search_terms_for_fullstack_keyword(self) -> None:
        expanded = _expand_search_terms("全端")
        self.assertIn("full stack", expanded)
        self.assertIn("full-stack engineer", expanded)
        self.assertIn("全端開發", expanded)

    def test_parse_page_matches_fullstack_titles_for_fullstack_keyword(self) -> None:
        adapter = OneOhFourJobsAdapter("全端", per_page=30)
        api_response = {
            "data": [
                {
                    "appearDate": "20260327",
                    "custName": "全端測試公司",
                    "description": "負責前後端整合與系統開發。",
                    "descSnippet": "負責前後端整合與系統開發。",
                    "jobAddrNoDesc": "台北市大安區",
                    "jobAddress": "復興南路",
                    "jobName": "Full Stack Engineer",
                    "link": {
                        "job": "https://www.104.com.tw/job/fullstack1",
                        "cust": "https://www.104.com.tw/company/fullstack-company",
                    },
                    "pcSkills": [],
                    "tags": {},
                }
            ],
            "metadata": {
                "pagination": {"count": 30, "currentPage": 1, "lastPage": 1, "total": 1}
            },
        }

        parsed = adapter.parse_page(
            JOB104_SEARCH_URL,
            json.dumps(api_response),
            "全端",
        )

        self.assertEqual(len(parsed.matches), 1)
        self.assertEqual(parsed.matches[0]["title"], "Full Stack Engineer")
        self.assertIn("full stack", parsed.matches[0]["matched_terms"])

    def test_parse_page_uses_api_results(self) -> None:
        adapter = OneOhFourJobsAdapter("後端", per_page=30)
        api_response = {
            "data": [
                {
                    "appearDate": "20260327",
                    "custName": "背景模式股份有限公司",
                    "description": "熟悉 TypeScript、NestJS 與 RESTful API 開發。",
                    "descSnippet": "熟悉 TypeScript、NestJS 與 [[[後端]]] API 開發。",
                    "jobAddrNoDesc": "台中市西屯區",
                    "jobAddress": "市政路",
                    "jobName": "Backend Engineer 後端工程師",
                    "jobNameSnippet": "Backend Engineer [[[後端]]]工程師",
                    "link": {
                        "job": "https://www.104.com.tw/job/8znis",
                        "cust": "https://www.104.com.tw/company/1a2x6bnoys",
                    },
                    "pcSkills": [
                        {"description": "TypeScript"},
                        {"description": "NestJS"},
                    ],
                    "salaryHigh": 75000,
                    "salaryLow": 50000,
                    "tags": {
                        "remote": {"desc": "遠端工作", "param": "isRemoteWork"}
                    },
                }
            ],
            "metadata": {
                "pagination": {"count": 30, "currentPage": 1, "lastPage": 3, "total": 90}
            },
        }

        parsed = adapter.parse_page(
            JOB104_SEARCH_URL,
            json.dumps(api_response),
            "後端",
        )

        self.assertEqual(parsed.title, "")
        self.assertEqual(parsed.meta_description, "")
        self.assertEqual(len(parsed.matches), 1)
        match = parsed.matches[0]
        self.assertEqual(match["title"], "Backend Engineer 後端工程師")
        self.assertEqual(match["company_name"], "背景模式股份有限公司")
        self.assertEqual(match["job_url"], "https://www.104.com.tw/job/8znis")
        self.assertEqual(match["company_url"], "https://www.104.com.tw/company/1a2x6bnoys")
        self.assertEqual(match["location"], "台中市西屯區 市政路")
        self.assertEqual(match["salary_min"], "50000")
        self.assertEqual(match["salary_max"], "75000")
        self.assertEqual(match["salary_currency"], "TWD")
        self.assertEqual(match["salary_type"], "unknown")
        self.assertEqual(match["salary_display"], "50000 - 75000 TWD")
        self.assertEqual(match["tags"], "TypeScript, NestJS, 遠端工作")
        self.assertEqual(match["content_updated_at"], "2026-03-27")
        self.assertEqual(match["matched_fields"], ["title", "summary"])
        self.assertIn("backend", match["matched_terms"])
        self.assertIn("後端", match["matched_terms"])
        self.assertIn(
            "https://www.104.com.tw/jobs/search/?keyword=%E5%BE%8C%E7%AB%AF&page=2",
            parsed.links,
        )

    def test_should_visit_stays_on_same_keyword_listing_pages(self) -> None:
        adapter = OneOhFourJobsAdapter("後端")
        self.assertTrue(
            adapter.should_visit(
                "https://www.104.com.tw/jobs/search/?keyword=%E5%BE%8C%E7%AB%AF&page=2"
            )
        )
        self.assertFalse(
            adapter.should_visit(
                "https://www.104.com.tw/jobs/search/?keyword=%E5%89%8D%E7%AB%AF&page=2"
            )
        )
        self.assertFalse(adapter.should_visit("https://www.104.com.tw/job/8znis"))
        self.assertFalse(
            adapter.should_visit(
                "https://www.104.com.tw/jobs/search/?keyword=%E5%BE%8C%E7%AB%AF&order=15"
            )
        )

    def test_parse_page_filters_out_summary_only_matches(self) -> None:
        adapter = OneOhFourJobsAdapter("後端", per_page=30)
        api_response = {
            "data": [
                {
                    "appearDate": "20260327",
                    "custName": "華義國際數位娛樂股份有限公司",
                    "description": "與前端、後端工程師協調，確保功能實現。",
                    "descSnippet": "與前端、[[[後端工程師]]]協調，確保功能實現。",
                    "jobAddrNoDesc": "台北市內湖區",
                    "jobAddress": "行愛路",
                    "jobName": "資深博弈遊戲開發企劃 A",
                    "link": {
                        "job": "https://www.104.com.tw/job/noisy1",
                        "cust": "https://www.104.com.tw/company/noisy-company",
                    },
                    "pcSkills": [],
                    "tags": {},
                }
            ],
            "metadata": {
                "pagination": {"count": 30, "currentPage": 1, "lastPage": 1, "total": 1}
            },
        }

        parsed = adapter.parse_page(
            JOB104_SEARCH_URL,
            json.dumps(api_response),
            "後端",
        )

        self.assertEqual(parsed.matches, [])

    def test_parse_page_keeps_tag_matches_even_without_title_match(self) -> None:
        adapter = OneOhFourJobsAdapter("後端", per_page=30)
        api_response = {
            "data": [
                {
                    "appearDate": "20260327",
                    "custName": "測試公司",
                    "description": "負責系統協作與平台串接。",
                    "descSnippet": "負責系統協作與平台串接。",
                    "jobAddrNoDesc": "台北市中山區",
                    "jobAddress": "南京東路",
                    "jobName": "Platform Engineer",
                    "link": {
                        "job": "https://www.104.com.tw/job/taghit1",
                        "cust": "https://www.104.com.tw/company/tag-company",
                    },
                    "pcSkills": [{"description": "Backend"}],
                    "tags": {},
                }
            ],
            "metadata": {
                "pagination": {"count": 30, "currentPage": 1, "lastPage": 1, "total": 1}
            },
        }

        parsed = adapter.parse_page(
            JOB104_SEARCH_URL,
            json.dumps(api_response),
            "後端",
        )

        self.assertEqual(len(parsed.matches), 1)
        self.assertEqual(parsed.matches[0]["matched_fields"], ["tags"])

    def test_parse_page_cleans_open_ended_salary_and_detects_monthly_type(self) -> None:
        adapter = OneOhFourJobsAdapter("後端", per_page=30)
        api_response = {
            "data": [
                {
                    "appearDate": "20260327",
                    "custName": "月薪測試公司",
                    "description": "後端 API 與資料服務開發。",
                    "descSnippet": "後端 API 與資料服務開發。",
                    "jobAddrNoDesc": "台北市信義區",
                    "jobAddress": "松高路",
                    "jobName": "後端工程師（Junior）月薪40,000~65,000",
                    "link": {
                        "job": "https://www.104.com.tw/job/salary1",
                        "cust": "https://www.104.com.tw/company/salary-company",
                    },
                    "salaryLow": 40000,
                    "salaryHigh": 9999999,
                    "pcSkills": [],
                    "tags": {},
                }
            ],
            "metadata": {
                "pagination": {"count": 30, "currentPage": 1, "lastPage": 1, "total": 1}
            },
        }

        parsed = adapter.parse_page(
            JOB104_SEARCH_URL,
            json.dumps(api_response),
            "後端",
        )

        self.assertEqual(len(parsed.matches), 1)
        match = parsed.matches[0]
        self.assertEqual(match["salary_min"], "40000")
        self.assertEqual(match["salary_max"], "")
        self.assertEqual(match["salary_type"], "per_month")
        self.assertEqual(match["salary_display"], "40000 TWD per_month")

    @patch("crawler.sites.site104.urlopen")
    def test_fetch_page_uses_only_api_and_preserves_request_contract(self, mock_urlopen) -> None:
        headers = Message()
        headers["Content-Type"] = "application/json; charset=utf-8"
        response = MagicMock()
        response.headers = headers
        response.getcode.return_value = 200
        response.read.return_value = json.dumps({
            "data": [{"jobName": "後端工程師", "link": {"job": "https://www.104.com.tw/job/example"}}],
            "metadata": {"pagination": {"lastPage": 3}},
        }).encode()
        mock_urlopen.return_value.__enter__.return_value = response
        adapter = OneOhFourJobsAdapter("後端", per_page=20)
        url = adapter.build_start_urls("後端")[0] + "&page=2"

        fetched = adapter.fetch_page(build_session("search-crawler/0.1"), url, timeout=7.5)
        parsed = adapter.parse_page(url, fetched.text, "後端")

        mock_urlopen.assert_called_once()
        request = mock_urlopen.call_args.args[0]
        self.assertEqual(
            request.full_url,
            "https://www.104.com.tw/jobs/search/api/jobs"
            "?page=2&pagesize=20&keyword=%E5%BE%8C%E7%AB%AF",
        )
        self.assertEqual(request.get_method(), "GET")
        self.assertEqual(request.get_header("Referer"), adapter.build_start_urls("後端")[0])
        self.assertEqual(request.get_header("User-agent"), JOB104_BROWSER_USER_AGENT)
        self.assertEqual(request.get_header("Accept"), "application/json, text/plain, */*")
        self.assertEqual(request.get_header("X-requested-with"), "XMLHttpRequest")
        self.assertIsNone(request.get_header("Cookie"))
        self.assertEqual(mock_urlopen.call_args.kwargs["timeout"], 7.5)
        self.assertEqual(fetched.status_code, 200)
        self.assertEqual(len(parsed.matches), 1)
        self.assertEqual(parsed.links, [adapter.build_start_urls("後端")[0] + "&page=3"])

    @patch("crawler.sites.site104.urlopen")
    def test_fetch_page_propagates_http_error(self, mock_urlopen) -> None:
        error = HTTPError(JOB104_SEARCH_URL, 403, "Forbidden", {}, None)
        mock_urlopen.side_effect = error
        try:
            with self.assertRaises(HTTPError) as caught:
                OneOhFourJobsAdapter("後端").fetch_page(build_session("test"), JOB104_SEARCH_URL, 5)
            self.assertIs(caught.exception, error)
            mock_urlopen.assert_called_once()
        finally:
            error.close()

    def test_parse_page_rejects_non_json_and_unexpected_shape(self) -> None:
        adapter = OneOhFourJobsAdapter("後端")
        for body in [
            "<html><title>Just a moment...</title></html>",
            "null", "[]", "{}", '{"data": {}}', '{"data": [null]}',
        ]:
            with self.subTest(body=body), self.assertRaisesRegex(ValueError, "104 search API"):
                adapter.parse_page(JOB104_SEARCH_URL, body, "後端")

    def test_parse_page_accepts_empty_results_and_stops_at_last_page(self) -> None:
        parsed = OneOhFourJobsAdapter("後端").parse_page(
            JOB104_SEARCH_URL,
            json.dumps({"data": [], "metadata": {"pagination": {"lastPage": 1}}}),
            "後端",
        )
        self.assertEqual(parsed.matches, [])
        self.assertEqual(parsed.links, [])


if __name__ == "__main__":
    unittest.main()
