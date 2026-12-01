import argparse
import io
import os
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from crawler.cli import (
    ALL_SITES_TOKEN,
    ENABLED_SITES_ENV_VAR,
    SiteRunFailed,
    SiteRunSummary,
    _default_google_sheet_name,
    _execute_requested_runs,
    _extract_crawl_issues,
    _format_crawl_stats_line,
    _format_run_summary_prefix,
    _list_cli_sites,
    _parse_keywords_arg,
    _print_site_run_summary,
    _raise_for_failed_runs,
    _resolve_google_sheet_name,
    _resolve_output_path,
    _keyword_output_slug,
    _resolve_requested_keywords,
    _resolve_requested_sites,
    _run_site,
    _validate_runtime_args,
    build_parser,
    main,
)
from crawler.google_sheets import SheetSyncResult
from crawler.records import flatten_job_records


class CliTests(unittest.TestCase):
    def test_default_google_sheet_name_uses_site(self) -> None:
        self.assertEqual(_default_google_sheet_name("cake"), "cake_jobs")
        self.assertEqual(_default_google_sheet_name("104"), "104_jobs")

    def test_resolve_google_sheet_name_prefers_explicit_flag(self) -> None:
        self.assertEqual(
            _resolve_google_sheet_name(
                site="104",
                explicit_name="custom_jobs",
                env_name="cake_jobs",
            ),
            "custom_jobs",
        )

    def test_resolve_google_sheet_name_uses_custom_env_value(self) -> None:
        self.assertEqual(
            _resolve_google_sheet_name(
                site="104",
                explicit_name=None,
                env_name="shared_jobs",
            ),
            "shared_jobs",
        )

    def test_resolve_google_sheet_name_uses_site_default_for_legacy_env(self) -> None:
        self.assertEqual(
            _resolve_google_sheet_name(
                site="104",
                explicit_name=None,
                env_name="cake_jobs",
            ),
            "104_jobs",
        )

    def test_extract_crawl_issues_includes_page_url(self) -> None:
        self.assertEqual(
            _extract_crawl_issues(
                [
                    {
                        "url": "https://www.104.com.tw/jobs/search/?keyword=%E5%BE%8C%E7%AB%AF",
                        "error": "104 search API request failed after establishing an anonymous session. Cookie/session behavior may have changed.",
                    }
                ]
            ),
            [
                "104 search API request failed after establishing an anonymous session. Cookie/session behavior may have changed. (page: https://www.104.com.tw/jobs/search/?keyword=%E5%BE%8C%E7%AB%AF)"
            ],
        )

    @patch("crawler.cli.sync_job_records")
    @patch("crawler.cli.crawl")
    def test_run_site_skips_sheet_sync_for_issue_only_reset_run(
        self,
        mock_crawl,
        mock_sync_job_records,
    ) -> None:
        mock_crawl.return_value = [
            {
                "site": "cake",
                "keyword": "後端",
                "url": "https://www.cake.me/jobs/%E5%BE%8C%E7%AB%AF/for-it",
                "error": "Cake Search API HTTP error: 403 Forbidden",
            }
        ]
        args = argparse.Namespace(
            keyword="後端",
            max_pages=1,
            per_page=20,
            delay=0,
            timeout=5,
            output="data/results.jsonl",
            user_agent="search-crawler/test",
            search_url_template=None,
            sync_google_sheet=True,
            google_sheet_id="sheet-123",
            google_sheet_name=None,
            google_service_account="secrets/google-service-account.json",
            reset_google_sheet=True,
            send_email_notification=False,
            send_machine_email_notification=False,
        )

        summary = _run_site(
            args,
            "cake",
            multi_site=False,
            multi_keyword=False,
        )

        mock_sync_job_records.assert_not_called()
        self.assertTrue(summary.sheet_sync_skipped)
        self.assertEqual(summary.records_found, 0)
        self.assertEqual(summary.appended_count, 0)
        self.assertEqual(summary.sheet_name, "cake_jobs")
        self.assertEqual(len(summary.crawl_issues), 1)
        self.assertIn("Cake Search API HTTP error: 403", summary.crawl_issues[0])

        buffer = io.StringIO()
        with redirect_stdout(buffer):
            _print_site_run_summary(
                summary,
                sync_google_sheet=True,
                send_email_notification=False,
                show_run_prefix=False,
                multi_keyword=False,
            )
        output = buffer.getvalue()
        self.assertIn(
            "skipped Google Sheet sync because crawl issues were detected.",
            output,
        )
        self.assertNotIn("synced 0 new rows", output)
        self.assertIn("sheet_skip=n/a sheet_new=n/a", output)

    @patch("crawler.cli.sync_job_records")
    @patch("crawler.cli.crawl")
    def test_run_site_skips_sheet_sync_for_issue_only_without_reset(
        self,
        mock_crawl,
        mock_sync_job_records,
    ) -> None:
        mock_crawl.return_value = [
            {
                "site": "cake",
                "keyword": "後端",
                "url": "https://www.cake.me/jobs/%E5%BE%8C%E7%AB%AF/for-it",
                "error": "Cake Search API HTTP error: 403 Forbidden",
            }
        ]
        args = argparse.Namespace(
            keyword="後端",
            max_pages=1,
            per_page=20,
            delay=0,
            timeout=5,
            output="data/results.jsonl",
            user_agent="search-crawler/test",
            search_url_template=None,
            sync_google_sheet=True,
            google_sheet_id="sheet-123",
            google_sheet_name=None,
            google_service_account="secrets/google-service-account.json",
            reset_google_sheet=False,
            send_email_notification=False,
            send_machine_email_notification=False,
        )

        summary = _run_site(
            args,
            "cake",
            multi_site=False,
            multi_keyword=False,
        )

        mock_sync_job_records.assert_not_called()
        self.assertTrue(summary.sheet_sync_skipped)
        self.assertEqual(summary.records_found, 0)
        self.assertEqual(summary.appended_count, 0)
        self.assertEqual(summary.sheet_name, "cake_jobs")
        self.assertEqual(len(summary.crawl_issues), 1)
        self.assertIn("Cake Search API HTTP error: 403", summary.crawl_issues[0])

        buffer = io.StringIO()
        with redirect_stdout(buffer):
            _print_site_run_summary(
                summary,
                sync_google_sheet=True,
                send_email_notification=False,
                show_run_prefix=False,
                multi_keyword=False,
            )
        output = buffer.getvalue()
        self.assertIn(
            "skipped Google Sheet sync because crawl issues were detected.",
            output,
        )
        self.assertNotIn("synced 0 new rows", output)
        self.assertIn("sheet_skip=n/a sheet_new=n/a", output)

    @patch("crawler.cli.sync_job_records")
    @patch("crawler.cli.crawl")
    def test_run_site_skips_sheet_sync_for_partial_records_with_reset(
        self,
        mock_crawl,
        mock_sync_job_records,
    ) -> None:
        mock_crawl.return_value = [
            {
                "site": "cake",
                "keyword": "後端",
                "url": "https://www.cake.me/jobs/%E5%BE%8C%E7%AB%AF/for-it",
                "status_code": 200,
                "matches": [
                    {
                        "type": "job_card",
                        "title": "Backend Engineer",
                        "company_name": "ACME",
                        "job_url": "https://www.cake.me/companies/acme/jobs/backend-engineer",
                        "company_url": "https://www.cake.me/companies/acme",
                        "summary": "Build APIs",
                        "matched_fields": ["title"],
                        "matched_terms": ["backend"],
                    }
                ],
                "links": [
                    "https://www.cake.me/jobs/%E5%BE%8C%E7%AB%AF/for-it?page=2",
                ],
            },
            {
                "site": "cake",
                "keyword": "後端",
                "url": "https://www.cake.me/jobs/%E5%BE%8C%E7%AB%AF/for-it?page=2",
                "error": "Cake Search API HTTP error: 500 Internal Server Error",
            },
        ]
        args = argparse.Namespace(
            keyword="後端",
            max_pages=2,
            per_page=20,
            delay=0,
            timeout=5,
            output="data/results.jsonl",
            user_agent="search-crawler/test",
            search_url_template=None,
            sync_google_sheet=True,
            google_sheet_id="sheet-123",
            google_sheet_name=None,
            google_service_account="secrets/google-service-account.json",
            reset_google_sheet=True,
            send_email_notification=False,
            send_machine_email_notification=False,
        )

        summary = _run_site(
            args,
            "cake",
            multi_site=False,
            multi_keyword=False,
        )

        mock_sync_job_records.assert_not_called()
        self.assertTrue(summary.sheet_sync_skipped)
        self.assertEqual(summary.records_found, 1)
        self.assertEqual(summary.appended_count, 0)
        self.assertEqual(summary.sheet_name, "cake_jobs")
        self.assertEqual(len(summary.crawl_issues), 1)
        self.assertIn("Cake Search API HTTP error: 500", summary.crawl_issues[0])

        buffer = io.StringIO()
        with redirect_stdout(buffer):
            _print_site_run_summary(
                summary,
                sync_google_sheet=True,
                send_email_notification=False,
                show_run_prefix=False,
                multi_keyword=False,
            )
        output = buffer.getvalue()
        self.assertIn(
            "skipped Google Sheet sync because crawl issues were detected.",
            output,
        )
        self.assertNotIn("synced 0 new rows", output)
        self.assertIn("sheet_skip=n/a sheet_new=n/a", output)

    @patch("crawler.cli.sync_job_records")
    @patch("crawler.cli.crawl")
    def test_run_site_syncs_partial_records_without_reset(
        self,
        mock_crawl,
        mock_sync_job_records,
    ) -> None:
        mock_crawl.return_value = [
            {
                "site": "cake",
                "keyword": "後端",
                "url": "https://www.cake.me/jobs/%E5%BE%8C%E7%AB%AF/for-it",
                "status_code": 200,
                "matches": [
                    {
                        "type": "job_card",
                        "title": "Backend Engineer",
                        "company_name": "ACME",
                        "job_url": "https://www.cake.me/companies/acme/jobs/backend-engineer",
                        "company_url": "https://www.cake.me/companies/acme",
                        "summary": "Build APIs",
                        "matched_fields": ["title"],
                        "matched_terms": ["backend"],
                    }
                ],
                "links": [],
            },
            {
                "site": "cake",
                "keyword": "後端",
                "url": "https://www.cake.me/jobs/%E5%BE%8C%E7%AB%AF/for-it?page=2",
                "error": "Cake Search API request timed out",
            },
        ]
        mock_sync_job_records.return_value = SheetSyncResult(
            appended_count=1,
            appended_records=[],
            skipped_count=0,
            sheet_name="cake_jobs",
            spreadsheet_id="sheet-123",
        )
        args = argparse.Namespace(
            keyword="後端",
            max_pages=2,
            per_page=20,
            delay=0,
            timeout=5,
            output="data/results.jsonl",
            user_agent="search-crawler/test",
            search_url_template=None,
            sync_google_sheet=True,
            google_sheet_id="sheet-123",
            google_sheet_name=None,
            google_service_account="secrets/google-service-account.json",
            reset_google_sheet=False,
            send_email_notification=False,
            send_machine_email_notification=False,
        )

        summary = _run_site(
            args,
            "cake",
            multi_site=False,
            multi_keyword=False,
        )

        mock_sync_job_records.assert_called_once()
        self.assertFalse(mock_sync_job_records.call_args.kwargs["reset_sheet"])
        self.assertFalse(summary.sheet_sync_skipped)
        self.assertEqual(summary.records_found, 1)
        self.assertEqual(summary.appended_count, 1)
        self.assertEqual(len(summary.crawl_issues), 1)

        buffer = io.StringIO()
        with redirect_stdout(buffer):
            _print_site_run_summary(
                summary,
                sync_google_sheet=True,
                send_email_notification=False,
                show_run_prefix=False,
                multi_keyword=False,
            )
        output = buffer.getvalue()
        self.assertIn("synced 1 new rows to cake_jobs", output)
        self.assertNotIn(
            "skipped Google Sheet sync because crawl issues were detected.",
            output,
        )
        self.assertIn("sheet_skip=0 sheet_new=1", output)

    def test_list_cli_sites_includes_all_mode(self) -> None:
        self.assertEqual(_list_cli_sites()[0], ALL_SITES_TOKEN)

    def test_resolve_requested_sites_expands_all_mode(self) -> None:
        self.assertEqual(_resolve_requested_sites("all"), ["cake", "104", "yourator"])

    def test_resolve_requested_sites_uses_enabled_sites_subset_for_all_mode(self) -> None:
        self.assertEqual(
            _resolve_requested_sites("all", enabled_sites_env="yourator, cake"),
            ["cake", "yourator"],
        )

    def test_resolve_requested_sites_rejects_unknown_enabled_site(self) -> None:
        with self.assertRaisesRegex(
            SystemExit,
            "contains unsupported providers",
        ):
            _resolve_requested_sites("all", enabled_sites_env="cake,linkedin")

    def test_resolve_requested_sites_rejects_empty_enabled_sites_for_all_mode(self) -> None:
        with self.assertRaisesRegex(
            SystemExit,
            "did not enable any supported providers",
        ):
            _resolve_requested_sites("all", enabled_sites_env="  ,  ")

    def test_resolve_requested_sites_allows_single_site_when_not_enabled(self) -> None:
        self.assertEqual(
            _resolve_requested_sites("104", enabled_sites_env="cake,yourator"),
            ["104"],
        )

    def test_resolve_output_path_adds_site_suffix_for_multi_site(self) -> None:
        self.assertEqual(
            _resolve_output_path("data/results.jsonl", "cake", multi_site=True),
            "data/results-cake.jsonl",
        )

    def test_resolve_output_path_keeps_single_site_path(self) -> None:
        self.assertEqual(
            _resolve_output_path("data/results.jsonl", "cake", multi_site=False),
            "data/results.jsonl",
        )

    def test_resolve_output_path_adds_keyword_suffix_for_multi_keyword_all_mode(
        self,
    ) -> None:
        self.assertEqual(
            _resolve_output_path(
                "data/results.jsonl",
                "cake",
                multi_site=True,
                keyword="後端",
                multi_keyword=True,
            ),
            "data/results-cake-後端.jsonl",
        )

    def test_resolve_output_path_slugifies_unsafe_keyword_characters(self) -> None:
        self.assertEqual(_keyword_output_slug("AI Agent"), "AI-Agent")
        self.assertEqual(_keyword_output_slug("foo/bar"), "foo-bar")
        self.assertEqual(
            _resolve_output_path(
                "data/results.jsonl",
                "cake",
                multi_site=True,
                keyword="AI Agent",
                multi_keyword=True,
            ),
            "data/results-cake-AI-Agent.jsonl",
        )

    def test_resolve_output_path_adds_site_and_keyword_for_single_site_multi_keyword(
        self,
    ) -> None:
        self.assertEqual(
            _resolve_output_path(
                "data/results.jsonl",
                "cake",
                multi_site=False,
                keyword="後端",
                multi_keyword=True,
            ),
            "data/results-cake-後端.jsonl",
        )

    def test_keyword_output_slug_rejects_empty_slug(self) -> None:
        with self.assertRaisesRegex(SystemExit, "empty output path suffix"):
            _keyword_output_slug("   ")

    def test_validate_runtime_args_rejects_shared_sheet_in_all_mode(self) -> None:
        args = argparse.Namespace(
            sync_google_sheet=True,
            google_sheet_id="sheet123",
            send_email_notification=False,
            send_machine_email_notification=False,
            google_sheet_name="shared_jobs",
        )

        with self.assertRaisesRegex(
            SystemExit,
            "does not support a shared worksheet name",
        ):
            _validate_runtime_args(args, multi_site=True)

    def test_validate_runtime_args_rejects_custom_env_sheet_in_all_mode(self) -> None:
        args = argparse.Namespace(
            sync_google_sheet=True,
            google_sheet_id="sheet123",
            send_email_notification=False,
            send_machine_email_notification=False,
            google_sheet_name=None,
        )

        with patch.dict(os.environ, {"GOOGLE_SHEET_NAME": "shared_jobs"}, clear=False):
            with self.assertRaisesRegex(
                SystemExit,
                "does not support a shared worksheet name",
            ):
                _validate_runtime_args(args, multi_site=True)

    def test_validate_runtime_args_all_mode_allows_custom_env_when_not_syncing(self) -> None:
        args = argparse.Namespace(
            sync_google_sheet=False,
            google_sheet_id=None,
            send_email_notification=False,
            send_machine_email_notification=False,
            google_sheet_name=None,
        )

        with patch.dict(os.environ, {"GOOGLE_SHEET_NAME": "shared_jobs"}, clear=False):
            _validate_runtime_args(args, multi_site=True)

    def test_resolve_requested_sites_reads_enabled_sites_from_env_by_default(self) -> None:
        with patch.dict(os.environ, {ENABLED_SITES_ENV_VAR: "104"}, clear=False):
            self.assertEqual(_resolve_requested_sites("all"), ["104"])

    def test_execute_requested_runs_continues_after_one_provider_failure(self) -> None:
        args = argparse.Namespace(keyword="後端", output="data/results.jsonl")

        with patch(
            "crawler.cli._run_site",
            side_effect=[
                SiteRunFailed(
                    SiteRunSummary(
                        site="cake",
                        keyword="後端",
                        output_path="data/results-cake.jsonl",
                        crawled_pages=4,
                        records_found=10,
                        appended_count=3,
                        skipped_count=7,
                        sheet_name="cake_jobs",
                    ),
                    "cake failed",
                ),
                SiteRunSummary(
                    site="104",
                    keyword="後端",
                    output_path="data/results-104.jsonl",
                    crawled_pages=3,
                    records_found=8,
                ),
            ],
        ) as run_site:
            summaries = _execute_requested_runs(args, ["cake", "104"], ["後端"])

        self.assertEqual(run_site.call_count, 2)
        self.assertEqual(len(summaries), 2)
        self.assertEqual(summaries[0].site, "cake")
        self.assertEqual(summaries[0].keyword, "後端")
        self.assertEqual(summaries[0].error, "cake failed")
        self.assertEqual(summaries[0].output_path, "data/results-cake.jsonl")
        self.assertEqual(summaries[0].appended_count, 3)
        self.assertEqual(summaries[0].sheet_name, "cake_jobs")
        self.assertEqual(summaries[1].site, "104")
        self.assertEqual(summaries[1].records_found, 8)

    def test_execute_requested_runs_uses_keyword_outer_site_inner_order(self) -> None:
        args = argparse.Namespace(keyword="", output="data/results.jsonl")
        calls: list[tuple[str, str]] = []

        def record_run(
            run_args: argparse.Namespace,
            site: str,
            *,
            multi_site: bool,
            multi_keyword: bool,
            reset_attempted_worksheets: set[tuple[str, str]],
        ) -> SiteRunSummary:
            calls.append((run_args.keyword, site))
            return SiteRunSummary(
                site=site,
                keyword=run_args.keyword,
                output_path=f"data/results-{site}-{run_args.keyword}.jsonl",
                crawled_pages=1,
                records_found=1,
            )

        with patch("crawler.cli._run_site", side_effect=record_run):
            summaries = _execute_requested_runs(
                args,
                ["cake", "104"],
                ["後端", "全端"],
            )

        self.assertEqual(
            calls,
            [
                ("後端", "cake"),
                ("後端", "104"),
                ("全端", "cake"),
                ("全端", "104"),
            ],
        )
        self.assertEqual(len(summaries), 4)
        self.assertEqual(summaries[2].keyword, "全端")
        self.assertEqual(summaries[2].site, "cake")

    def test_execute_requested_runs_continues_after_keyword_run_failure(self) -> None:
        args = argparse.Namespace(keyword="", output="data/results.jsonl")

        with patch(
            "crawler.cli._run_site",
            side_effect=[
                SiteRunFailed(
                    SiteRunSummary(
                        site="cake",
                        keyword="後端",
                        output_path="data/results-cake-後端.jsonl",
                        crawled_pages=0,
                        records_found=0,
                    ),
                    "cake failed",
                ),
                SiteRunSummary(
                    site="cake",
                    keyword="全端",
                    output_path="data/results-cake-全端.jsonl",
                    crawled_pages=2,
                    records_found=4,
                ),
            ],
        ):
            summaries = _execute_requested_runs(args, ["cake"], ["後端", "全端"])

        self.assertEqual(len(summaries), 2)
        self.assertEqual(summaries[0].error, "cake failed")
        self.assertEqual(summaries[1].records_found, 4)

    def test_raise_for_failed_runs_raises_non_zero_exit(self) -> None:
        with self.assertRaises(SystemExit) as exc:
            _raise_for_failed_runs(
                [
                    SiteRunSummary(
                        site="cake",
                        output_path="data/results-cake.jsonl",
                        crawled_pages=3,
                        records_found=8,
                    ),
                    SiteRunSummary(
                        site="104",
                        keyword="後端",
                        output_path="data/results-104.jsonl",
                        crawled_pages=3,
                        records_found=8,
                        error="104 failed",
                    ),
                ]
            )

        self.assertEqual(exc.exception.code, 1)

    def test_raise_for_failed_runs_allows_successful_multi_site_run(self) -> None:
        _raise_for_failed_runs(
            [
                SiteRunSummary(
                    site="cake",
                    output_path="data/results-cake.jsonl",
                    crawled_pages=3,
                    records_found=8,
                ),
                SiteRunSummary(
                    site="104",
                    output_path="data/results-104.jsonl",
                    crawled_pages=3,
                    records_found=8,
                ),
            ]
        )

    def test_format_run_summary_prefix_for_multi_keyword(self) -> None:
        summary = SiteRunSummary(
            site="cake",
            keyword="全端",
            output_path="data/results-cake-全端.jsonl",
            crawled_pages=1,
            records_found=1,
        )
        self.assertEqual(
            _format_run_summary_prefix(summary, show_run_prefix=True, multi_keyword=True),
            "全端 / cake: ",
        )

    def test_resolve_requested_keywords_uses_positional_keyword(self) -> None:
        self.assertEqual(_resolve_requested_keywords("後端", None), ["後端"])

    def test_resolve_requested_keywords_parses_comma_separated_keywords(self) -> None:
        self.assertEqual(
            _resolve_requested_keywords(None, "後端,全端,AI"),
            ["後端", "全端", "AI"],
        )

    def test_resolve_requested_keywords_trims_whitespace(self) -> None:
        self.assertEqual(
            _resolve_requested_keywords(None, "後端, 全端, AI"),
            ["後端", "全端", "AI"],
        )

    def test_resolve_requested_keywords_rejects_empty_keywords_arg(self) -> None:
        with self.assertRaisesRegex(SystemExit, "did not resolve to any keywords"):
            _resolve_requested_keywords(None, ",, ")

    def test_resolve_requested_keywords_rejects_positional_and_flag_together(self) -> None:
        with self.assertRaisesRegex(SystemExit, "not both"):
            _resolve_requested_keywords("後端", "全端,AI")

    def test_resolve_requested_keywords_rejects_positional_and_empty_keywords_flag(
        self,
    ) -> None:
        with self.assertRaisesRegex(SystemExit, "not both"):
            _resolve_requested_keywords("後端", ",,")

    def test_resolve_requested_keywords_requires_keyword_source(self) -> None:
        with self.assertRaisesRegex(
            SystemExit,
            "site and keyword are required unless --list-sites is used",
        ):
            _resolve_requested_keywords(None, None)

    def test_parse_keywords_arg_returns_empty_list_for_none(self) -> None:
        self.assertEqual(_parse_keywords_arg(None), [])

    def test_format_crawl_stats_line_sync_mode(self) -> None:
        summary = SiteRunSummary(
            site="cake",
            keyword="後端",
            output_path="data/results.jsonl",
            crawled_pages=9,
            records_found=180,
            appended_count=3,
            skipped_count=177,
        )
        self.assertEqual(
            _format_crawl_stats_line(summary, sync_google_sheet=True),
            "[crawl-stats] site=cake keyword=後端 pages=9 found=180 "
            "sheet_skip=177 sheet_new=3",
        )

    def test_format_crawl_stats_line_non_sync_mode(self) -> None:
        summary = SiteRunSummary(
            site="104",
            keyword="全端",
            output_path="data/results.jsonl",
            crawled_pages=5,
            records_found=42,
        )
        self.assertEqual(
            _format_crawl_stats_line(summary, sync_google_sheet=False),
            "[crawl-stats] site=104 keyword=全端 pages=5 found=42 "
            "sheet_skip=n/a sheet_new=n/a",
        )

    def test_format_crawl_stats_line_skipped_sync_uses_n_a(self) -> None:
        summary = SiteRunSummary(
            site="cake",
            keyword="後端",
            output_path="data/results.jsonl",
            crawled_pages=1,
            records_found=0,
            sheet_sync_skipped=True,
            crawl_issues=["Cake Search API HTTP error: 403 Forbidden"],
        )
        self.assertEqual(
            _format_crawl_stats_line(summary, sync_google_sheet=True),
            "[crawl-stats] site=cake keyword=後端 pages=1 found=0 "
            "sheet_skip=n/a sheet_new=n/a",
        )

    def test_print_site_run_summary_skipped_sync_explains_reason(self) -> None:
        summary = SiteRunSummary(
            site="cake",
            keyword="後端",
            output_path="data/results.jsonl",
            crawled_pages=1,
            records_found=0,
            sheet_name="cake_jobs",
            sheet_sync_skipped=True,
            crawl_issues=["Cake Search API HTTP error: 403 Forbidden"],
        )
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            _print_site_run_summary(
                summary,
                sync_google_sheet=True,
                send_email_notification=False,
                show_run_prefix=False,
                multi_keyword=False,
            )

        output = buffer.getvalue()
        self.assertEqual(
            output,
            "skipped Google Sheet sync because crawl issues were detected.\n"
            "[crawl-stats] site=cake keyword=後端 pages=1 found=0 "
            "sheet_skip=n/a sheet_new=n/a\n",
        )
        self.assertNotIn("synced 0 new rows", output)

    def test_print_site_run_summary_sync_mode_includes_crawl_stats(self) -> None:
        summary = SiteRunSummary(
            site="cake",
            keyword="後端",
            output_path="data/results.jsonl",
            crawled_pages=9,
            records_found=180,
            appended_count=3,
            skipped_count=177,
            sheet_name="cake_jobs",
        )
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            _print_site_run_summary(
                summary,
                sync_google_sheet=True,
                send_email_notification=False,
                show_run_prefix=False,
                multi_keyword=False,
            )

        self.assertEqual(
            buffer.getvalue(),
            "synced 3 new rows to cake_jobs; skipped 177 duplicates.\n"
            "[crawl-stats] site=cake keyword=後端 pages=9 found=180 "
            "sheet_skip=177 sheet_new=3\n",
        )

    def test_print_site_run_summary_non_sync_mode_includes_crawl_stats(self) -> None:
        summary = SiteRunSummary(
            site="yourator",
            keyword="AI",
            output_path="data/results.jsonl",
            crawled_pages=2,
            records_found=11,
        )
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            _print_site_run_summary(
                summary,
                sync_google_sheet=False,
                send_email_notification=False,
                show_run_prefix=False,
                multi_keyword=False,
            )

        self.assertEqual(
            buffer.getvalue(),
            "crawled 2 pages and found 11 jobs.\n"
            "[crawl-stats] site=yourator keyword=AI pages=2 found=11 "
            "sheet_skip=n/a sheet_new=n/a\n",
        )

    def test_print_site_run_summary_failed_run_omits_crawl_stats(self) -> None:
        summary = SiteRunSummary(
            site="cake",
            keyword="後端",
            output_path="data/results.jsonl",
            crawled_pages=0,
            records_found=0,
            error="network timeout",
        )
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            _print_site_run_summary(
                summary,
                sync_google_sheet=True,
                send_email_notification=False,
                show_run_prefix=True,
                multi_keyword=False,
            )

        self.assertEqual(buffer.getvalue(), "cake: failed: network timeout\n")

    def test_print_site_run_summary_multi_keyword_prints_per_keyword_stats(
        self,
    ) -> None:
        summaries = [
            SiteRunSummary(
                site="cake",
                keyword="後端",
                output_path="data/results-cake-後端.jsonl",
                crawled_pages=9,
                records_found=180,
                appended_count=2,
                skipped_count=178,
                sheet_name="cake_jobs",
            ),
            SiteRunSummary(
                site="cake",
                keyword="全端",
                output_path="data/results-cake-全端.jsonl",
                crawled_pages=9,
                records_found=150,
                appended_count=1,
                skipped_count=149,
                sheet_name="cake_jobs",
            ),
        ]
        lines: list[str] = []
        for summary in summaries:
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                _print_site_run_summary(
                    summary,
                    sync_google_sheet=True,
                    send_email_notification=False,
                    show_run_prefix=True,
                    multi_keyword=True,
                )
            lines.append(buffer.getvalue())

        self.assertIn(
            "[crawl-stats] site=cake keyword=後端 pages=9 found=180 "
            "sheet_skip=178 sheet_new=2",
            lines[0],
        )
        self.assertIn(
            "[crawl-stats] site=cake keyword=全端 pages=9 found=150 "
            "sheet_skip=149 sheet_new=1",
            lines[1],
        )


class WorksheetResetTests(unittest.TestCase):
    def setUp(self) -> None:
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.crawl = self.enterContext(patch("crawler.cli.crawl"))
        self.sync = self.enterContext(patch("crawler.cli.sync_job_records"))
        self.human_email = self.enterContext(patch("crawler.cli.send_new_jobs_email"))
        self.json_email = self.enterContext(patch("crawler.cli.send_new_jobs_json_email"))
        self.alert_email = self.enterContext(patch("crawler.cli.send_crawl_alert_email"))
        self.sheets = {}
        self.sync.side_effect = self.sync_in_memory
        self.crawl.side_effect = lambda config: self.pages(config.site, config.keyword)

    @staticmethod
    def pages(site, keyword, *, issues=False, valid=True):
        pages = []
        if valid:
            pages.append({
                "site": site,
                "keyword": keyword,
                "url": f"https://example.com/{site}/search",
                "matches": [{
                    "job_url": f"https://example.com/{site}/{keyword}",
                    "title": f"{keyword} Engineer",
                }],
            })
        if issues:
            pages.append({"error": "Page 2 timed out"})
        return pages

    def sync_in_memory(
        self, *, records, spreadsheet_id, sheet_name, service_account_path, reset_sheet
    ):
        target = (spreadsheet_id, sheet_name)
        if reset_sheet:
            self.sheets[target] = []
        rows = self.sheets.setdefault(target, [])
        existing_urls = {record.job_url for record in rows}
        appended = [record for record in records if record.job_url not in existing_urls]
        rows.extend(appended)
        return SheetSyncResult(
            appended_count=len(appended),
            appended_records=appended,
            skipped_count=len(records) - len(appended),
            sheet_name=sheet_name,
            spreadsheet_id=spreadsheet_id,
        )

    def args(self, *cli_args):
        return build_parser().parse_args([
            *cli_args,
            "--output", "mock-results.jsonl",
            "--sync-google-sheet", "--google-sheet-id", "mock-spreadsheet",
            "--google-service-account", "mock-credentials.json",
        ])

    def run_cli(self, args):
        with patch("crawler.cli.load_dotenv"), patch(
            "argparse.ArgumentParser.parse_args", return_value=args
        ), redirect_stdout(io.StringIO()):
            main()

    def reset_flags(self):
        return [call.kwargs["reset_sheet"] for call in self.sync.call_args_list]

    def sheet_keywords(self, sheet_name="cake_jobs", spreadsheet_id="mock-spreadsheet"):
        return [record.keyword for record in self.sheets[(spreadsheet_id, sheet_name)]]

    def test_cli_allows_multi_keyword_reset_and_preserves_earlier_rows(self) -> None:
        self.run_cli(self.args("cake", "--keywords", "backend,fullstack", "--reset-google-sheet"))

        self.assertEqual(self.reset_flags(), [True, False])
        self.assertEqual(self.sheet_keywords(), ["backend", "fullstack"])

    def test_cli_single_keyword_reset_still_clears_history(self) -> None:
        self.sheets[("mock-spreadsheet", "cake_jobs")] = flatten_job_records(
            self.pages("cake", "historical")
        )
        self.run_cli(self.args("cake", "backend", "--reset-google-sheet"))

        self.assertEqual(self.reset_flags(), [True])
        self.assertEqual(self.sheet_keywords(), ["backend"])

    def test_cli_multi_keyword_without_reset_preserves_history(self) -> None:
        self.sheets[("mock-spreadsheet", "cake_jobs")] = flatten_job_records(
            self.pages("cake", "historical")
        )
        self.run_cli(self.args("cake", "--keywords", "backend,fullstack"))

        self.assertEqual(self.reset_flags(), [False, False])
        self.assertEqual(self.sheet_keywords(), ["historical", "backend", "fullstack"])

    def test_first_keyword_with_issues_leaves_reset_pending(self) -> None:
        for valid in (False, True):
            with self.subTest(first_keyword_has_valid_records=valid):
                self.sync.reset_mock()
                self.crawl.side_effect = [
                    self.pages("cake", "backend", issues=True, valid=valid),
                    self.pages("cake", "fullstack"),
                ]
                summaries = _execute_requested_runs(
                    self.args("cake", "--reset-google-sheet"), ["cake"], ["backend", "fullstack"]
                )

                self.assertTrue(summaries[0].sheet_sync_skipped)
                self.assertEqual(summaries[0].records_found, int(valid))
                self.assertEqual(self.reset_flags(), [True])
                self.assertEqual(self.sheet_keywords(), ["fullstack"])

    def test_later_partial_keyword_appends_valid_rows_without_reset(self) -> None:
        self.crawl.side_effect = [
            self.pages("cake", "backend"),
            self.pages("cake", "fullstack", issues=True),
        ]
        summaries = _execute_requested_runs(
            self.args("cake", "--reset-google-sheet"), ["cake"], ["backend", "fullstack"]
        )

        self.assertEqual(self.reset_flags(), [True, False])
        self.assertEqual(self.sheet_keywords(), ["backend", "fullstack"])
        self.assertFalse(summaries[1].sheet_sync_skipped)
        self.assertEqual(summaries[1].appended_count, 1)
        self.assertEqual(summaries[1].crawl_issues, ["Page 2 timed out"])

    def test_later_issue_only_or_failed_keyword_preserves_earlier_rows(self) -> None:
        for later_result in (
            self.pages("cake", "fullstack", issues=True, valid=False),
            RuntimeError("Crawl failed"),
        ):
            with self.subTest(later_result=later_result):
                self.sync.reset_mock()
                self.crawl.side_effect = [self.pages("cake", "backend"), later_result]
                summaries = _execute_requested_runs(
                    self.args("cake", "--reset-google-sheet"), ["cake"], ["backend", "fullstack"]
                )

                self.assertEqual(self.reset_flags(), [True])
                self.assertEqual(self.sheet_keywords(), ["backend"])
                self.assertTrue(summaries[1].sheet_sync_skipped or summaries[1].error)

    def test_multi_site_multi_keyword_resets_each_worksheet_once(self) -> None:
        self.run_cli(self.args("all", "--keywords", "backend,fullstack", "--reset-google-sheet"))

        self.assertEqual(self.reset_flags(), [True, True, True, False, False, False])
        for site in ("cake", "104", "yourator"):
            self.assertEqual(self.sheet_keywords(f"{site}_jobs"), ["backend", "fullstack"])

    def test_pending_reset_is_independent_for_each_worksheet(self) -> None:
        self.crawl.side_effect = [
            self.pages("cake", "backend", issues=True),
            self.pages("104", "backend"),
            self.pages("cake", "fullstack"),
            self.pages("104", "fullstack", issues=True),
        ]
        _execute_requested_runs(
            self.args("all", "--reset-google-sheet"), ["cake", "104"], ["backend", "fullstack"]
        )

        self.assertEqual(
            [(call.kwargs["sheet_name"], call.kwargs["reset_sheet"]) for call in self.sync.call_args_list],
            [("104_jobs", True), ("cake_jobs", True), ("104_jobs", False)],
        )
        self.assertEqual(self.sheet_keywords("cake_jobs"), ["fullstack"])
        self.assertEqual(self.sheet_keywords("104_jobs"), ["backend", "fullstack"])

    def test_each_execution_has_fresh_reset_state(self) -> None:
        args = self.args("cake", "--reset-google-sheet")
        for _ in range(2):
            _execute_requested_runs(args, ["cake"], ["backend", "fullstack"])

        self.assertEqual(self.reset_flags(), [True, False, True, False])
        self.assertEqual(self.sheet_keywords(), ["backend", "fullstack"])

    def test_reset_is_keyed_by_spreadsheet_id_and_resolved_sheet_name(self) -> None:
        args = self.args("cake", "--reset-google-sheet")
        reset_attempted_worksheets = set()
        targets = [
            ("mock-spreadsheet", "custom_jobs"),
            ("other-spreadsheet", "custom_jobs"),
            ("mock-spreadsheet", "other_jobs"),
        ]
        for keyword in ("backend", "fullstack"):
            args.keyword = keyword
            for spreadsheet_id, sheet_name in targets:
                args.google_sheet_id = spreadsheet_id
                args.google_sheet_name = sheet_name
                _run_site(
                    args, "cake", multi_site=False, multi_keyword=True,
                    reset_attempted_worksheets=reset_attempted_worksheets,
                )

        self.assertEqual(self.reset_flags(), [True, True, True, False, False, False])
        for spreadsheet_id, sheet_name in targets:
            self.assertEqual(self.sheet_keywords(sheet_name, spreadsheet_id), ["backend", "fullstack"])

    def test_sync_failure_after_writing_does_not_allow_another_reset(self) -> None:
        def write_then_fail(**kwargs):
            result = self.sync_in_memory(**kwargs)
            if kwargs["reset_sheet"]:
                raise RuntimeError("Response lost after Sheet mutation")
            return result

        self.sync.side_effect = write_then_fail
        summaries = _execute_requested_runs(
            self.args("cake", "--reset-google-sheet"), ["cake"], ["backend", "fullstack"]
        )

        self.assertEqual(summaries[0].error, "Response lost after Sheet mutation")
        self.assertEqual(self.reset_flags(), [True, False])
        self.assertEqual(self.sheet_keywords(), ["backend", "fullstack"])

    def test_emails_use_only_each_keywords_appended_rows(self) -> None:
        def overlapping_results(config):
            pages = self.pages(config.site, config.keyword)
            pages[0]["matches"].append({"job_url": "https://example.com/shared", "title": "Shared job"})
            if config.keyword == "fullstack":
                pages.append({"error": "Page 2 timed out"})
            return pages

        self.crawl.side_effect = overlapping_results
        args = self.args(
            "cake", "--keywords", "backend,fullstack", "--reset-google-sheet",
            "--send-email-notification", "--send-machine-email-notification",
            "--smtp-host", "smtp.example.com", "--smtp-from-email", "crawler@example.com",
            "--smtp-to-email", "human@example.com", "--machine-email-to", "machine@example.com",
        )
        self.run_cli(args)

        self.assertEqual(self.reset_flags(), [True, False])
        self.assertEqual(self.sheet_keywords(), ["backend", "backend", "fullstack"])
        for email in (self.human_email, self.json_email):
            self.assertEqual(email.call_count, 2)
            self.assertEqual(
                [(call.kwargs["keyword"], [record.job_url for record in call.kwargs["records"]])
                 for call in email.call_args_list],
                [
                    ("backend", ["https://example.com/cake/backend", "https://example.com/shared"]),
                    ("fullstack", ["https://example.com/cake/fullstack"]),
                ],
            )
        self.assertEqual(self.human_email.call_args.kwargs["crawl_issues"], ["Page 2 timed out"])
        self.alert_email.assert_not_called()


if __name__ == "__main__":
    unittest.main()
