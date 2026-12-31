import copy
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from crawler.sites.base import ParsedPage
from crawler.sites.cake import CakeItJobsAdapter
from crawler.sites.site104 import JOB104_SEARCH_URL, OneOhFourJobsAdapter
from crawler.sites.yourator import YOURATOR_JOBS_URL, YouratorJobsAdapter


FIXTURES_DIR = Path(__file__).parent / "fixtures"
API_CASES = ("104", "yourator", "yourator_search", "cake")
SITE_NAMES = {
    "104": "104",
    "yourator": "Yourator",
    "yourator_search": "Yourator",
    "cake": "Cake",
}


def load_fixture(api: str, name: str = "valid_page") -> dict:
    site = "yourator" if api == "yourator_search" else api
    prefix = "search_" if api == "yourator_search" else ""
    path = FIXTURES_DIR / site / f"{prefix}{name}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def job_container(api: str, payload: dict) -> tuple[dict, str]:
    if api == "yourator":
        return payload["payload"], "jobs"
    return payload, "jobs" if api == "yourator_search" else "data"


class SiteFormatDetectionTests(unittest.TestCase):
    def setUp(self) -> None:
        # Fail immediately if any new adapter test accidentally tries to fetch.
        for target in (
            "crawler.sites.site104.build_opener",
            "crawler.sites.yourator.urlopen",
            "crawler.sites.cake.urlopen",
        ):
            self.enterContext(patch(target, side_effect=AssertionError("network is forbidden")))
        self.detail = self.enterContext(
            patch(
                "crawler.sites.yourator._fetch_job_detail",
                return_value=SimpleNamespace(
                    summary="開發 API 服務。", content_updated_at="2026-11-30"
                ),
            )
        )

    def parse(self, api: str, payload: object) -> ParsedPage:
        if api == "104":
            with patch("crawler.sites.site104._fetch_search_api_page", return_value=payload):
                return OneOhFourJobsAdapter("backend").parse_page(
                    JOB104_SEARCH_URL, "", "backend"
                )
        if api.startswith("yourator"):
            jobs_payload = (
                payload if api == "yourator" else load_fixture("yourator", "empty_page")
            )
            search_payload = (
                payload if api == "yourator_search"
                else load_fixture("yourator_search", "empty_page")
            )
            # Mock decoded HTTP responses, retaining the real v4 payload unwrap.
            with patch(
                "crawler.sites.yourator._fetch_json",
                side_effect=[jobs_payload, search_payload],
            ):
                return YouratorJobsAdapter("backend").parse_page(
                    YOURATOR_JOBS_URL, "", "backend"
                )
        return CakeItJobsAdapter("backend").parse_page(
            "https://www.cake.me/jobs/backend/for-it", json.dumps(payload), "backend"
        )

    def assert_format_error(self, api: str, payload: object, field: str = "") -> None:
        with self.assertRaises(RuntimeError) as raised:
            self.parse(api, payload)
        message = str(raised.exception)
        self.assertIn(SITE_NAMES[api], message)
        self.assertIn("site data format may have changed", message)
        self.assertIn(field, message)

    def test_valid_fixtures_map_expected_jobs_and_pagination(self) -> None:
        expected_urls = {
            "104": "https://www.104.com.tw/job/sample-api",
            "yourator": "https://www.yourator.co/companies/sample-software/jobs/900001",
            "yourator_search": "https://www.yourator.co/companies/sample-software/jobs/900001",
            "cake": "https://www.cake.me/companies/sample-software/jobs/sample-api",
        }
        for api in API_CASES:
            with self.subTest(api=api):
                parsed = self.parse(api, load_fixture(api))
                self.assertEqual(
                    [job["title"] for job in parsed.matches],
                    ["Backend Engineer", "Senior Backend Engineer"],
                )
                self.assertEqual(parsed.matches[0]["job_url"], expected_urls[api])
                self.assertIn("範例軟體", parsed.matches[0]["company_name"])
                self.assertEqual(parsed.matches[0]["salary_min"], "60000")
                if api != "yourator_search":
                    self.assertEqual(len(parsed.links), 1)
                    self.assertIn("page=2", parsed.links[0])

    def test_empty_fixtures_return_no_jobs_without_error(self) -> None:
        for api in API_CASES:
            with self.subTest(api=api):
                parsed = self.parse(api, load_fixture(api, "empty_page"))
                self.assertEqual(parsed.matches, [])
                self.assertEqual(parsed.links, [])
        self.detail.assert_not_called()

    def test_format_changed_fixtures_raise_site_named_runtime_error(self) -> None:
        for api in API_CASES:
            with self.subTest(api=api):
                self.assert_format_error(api, load_fixture(api, "format_changed_page"))
        self.detail.assert_not_called()

    def test_missing_or_wrong_list_container_is_not_an_empty_page(self) -> None:
        for api in API_CASES:
            for value in (None, {}, "renamed structure"):
                with self.subTest(api=api, value=value):
                    payload = load_fixture(api)
                    container, key = job_container(api, payload)
                    container[key] = value
                    self.assert_format_error(api, payload, key)
            with self.subTest(api=api, missing=True):
                payload = load_fixture(api)
                container, key = job_container(api, payload)
                container["positions"] = container.pop(key)
                self.assert_format_error(api, payload, key)

    def test_non_object_response_raises_runtime_error(self) -> None:
        for api in API_CASES:
            # 104's fetch helper uses None as its existing transport-failure sentinel.
            for value in ([], False, "unexpected"):
                with self.subTest(api=api, value=value):
                    self.assert_format_error(api, value)

    def test_one_bad_job_among_good_jobs_is_skipped(self) -> None:
        for api in API_CASES:
            for bad_job in (None, [], "unexpected", {}, {"name": "Backend", "company": None}):
                with self.subTest(api=api, bad_job=bad_job):
                    payload = load_fixture(api)
                    container, key = job_container(api, payload)
                    container[key].insert(1, bad_job)
                    self.assertEqual(len(self.parse(api, payload).matches), 2)

    def test_strict_majority_threshold_and_all_invalid(self) -> None:
        for api in API_CASES:
            for good_count, bad_count, should_fail in ((1, 1, False), (1, 2, True), (0, 1, True)):
                with self.subTest(api=api, good=good_count, bad=bad_count):
                    payload = load_fixture(api)
                    container, key = job_container(api, payload)
                    container[key] = container[key][:good_count] + [{} for _ in range(bad_count)]
                    if should_fail:
                        self.assert_format_error(api, payload)
                    else:
                        self.assertEqual(len(self.parse(api, payload).matches), good_count)

    def test_renamed_required_job_fields_fail_before_keyword_filtering(self) -> None:
        required_fields = {
            "104": ("jobName", "custName", "link.job"),
            "yourator": ("name", "company.brand"),
            "yourator_search": ("name", "id", "company.brand", "company.enName"),
            "cake": ("title", "path", "page.name", "page.path"),
        }
        for api, fields in required_fields.items():
            for field in fields:
                with self.subTest(api=api, field=field):
                    payload = load_fixture(api)
                    container, key = job_container(api, payload)
                    for job in container[key]:
                        parts = field.split(".")
                        parent = job if len(parts) == 1 else job[parts[0]]
                        parent["renamed_" + parts[-1]] = parent.pop(parts[-1])
                    self.assert_format_error(api, payload, field)

    def test_malformed_optional_containers_are_counted_as_bad_jobs(self) -> None:
        fields = {
            "104": "pcSkills",
            "yourator": "tags",
            "yourator_search": "category",
            "cake": "salary",
        }
        for api, field in fields.items():
            with self.subTest(api=api):
                payload = load_fixture(api)
                container, key = job_container(api, payload)
                bad = copy.deepcopy(container[key][0])
                bad[field] = 123
                container[key].append(bad)
                self.assertEqual(len(self.parse(api, payload).matches), 2)
                container[key] = [bad]
                self.assert_format_error(api, payload, field)

    def test_valid_jobs_with_no_keyword_match_are_not_format_failures(self) -> None:
        for api in API_CASES:
            with self.subTest(api=api):
                payload = load_fixture(api)
                container, key = job_container(api, payload)
                title_key = "jobName" if api == "104" else "title" if api == "cake" else "name"
                for job in container[key]:
                    job[title_key] = "Accountant"
                    if api == "yourator_search":
                        job["category"]["name"] = "Accounting"
                        job["content"] = "<p>Prepare financial reports.</p>"
                    if api == "cake":
                        job["description"] = "Prepare financial reports."
                    job["tags"] = {} if api == "104" else []
                self.assertEqual(self.parse(api, payload).matches, [])
        self.detail.assert_not_called()

    def test_104_keeps_title_snippet_fallback(self) -> None:
        payload = load_fixture("104")
        for job in payload["data"]:
            job["jobNameSnippet"] = job.pop("jobName")
            job["jobName"] = None
        self.assertEqual(len(self.parse("104", payload).matches), 2)

    def test_yourator_keeps_company_path_and_id_url_fallback(self) -> None:
        payload = load_fixture("yourator")
        for job in payload["payload"]["jobs"]:
            job["path"] = None
        parsed = self.parse("yourator", payload)
        self.assertEqual(len(parsed.matches), 2)
        self.assertEqual(
            parsed.matches[0]["job_url"],
            "https://www.yourator.co/companies/sample-software/jobs/900001",
        )

    def test_yourator_requires_url_parts_when_job_path_is_missing(self) -> None:
        for field in ("id", "company.path"):
            with self.subTest(field=field):
                payload = load_fixture("yourator")
                for job in payload["payload"]["jobs"]:
                    del job["path"]
                    if field == "id":
                        del job["id"]
                    else:
                        del job["company"]["path"]
                self.assert_format_error("yourator", payload, "path or (company.path and id)")

    def test_yourator_requires_payload_wrapper(self) -> None:
        for payload in ({"renamed_payload": {}}, {"payload": []}, {"payload": None}):
            with self.subTest(payload=payload):
                self.assert_format_error("yourator", payload, "payload")

    def test_missing_pagination_fields_raise_instead_of_truncating(self) -> None:
        fields = (
            ("104", "lastPage"),
            ("yourator", "hasMore"),
            ("yourator", "nextPage"),
            ("cake", "total_pages"),
            ("cake", "current_page"),
        )
        for api, field in fields:
            with self.subTest(api=api, field=field):
                payload = load_fixture(api)
                container = payload
                if api == "104":
                    container = payload["metadata"]["pagination"]
                elif api == "yourator":
                    container = payload["payload"]
                container["renamed_" + field] = container.pop(field)
                self.assert_format_error(api, payload, field)


if __name__ == "__main__":
    unittest.main()
