import io
import json
import os
import unittest
from contextlib import redirect_stdout
from dataclasses import asdict
from unittest.mock import patch

from crawler.cli import SiteRunFailed, _run_site, build_parser, main
from crawler.emailer import _build_json_body, _build_plain_text_body
from crawler.google_sheets import SheetSyncResult
from crawler.records import flatten_job_records


class CrawlNotificationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.crawl = self.enterContext(patch("crawler.cli.crawl"))
        self.sync = self.enterContext(patch("crawler.cli.sync_job_records"))
        smtp = self.enterContext(patch("crawler.emailer.smtplib.SMTP"))
        self.server = smtp.return_value.__enter__.return_value
        self.enterContext(patch.dict(os.environ, {"GOOGLE_SHEET_NAME": ""}))
        self.args = build_parser().parse_args([
            "cake", "後端", "--sync-google-sheet", "--google-sheet-id", "sheet-123",
            "--send-email-notification", "--smtp-host", "smtp.example.com",
            "--smtp-port", "587", "--smtp-username", "operator",
            "--smtp-password", "password", "--smtp-from-email", "crawler@example.com",
            "--smtp-to-email", "human@example.com", "--send-machine-email-notification",
            "--machine-email-to", "machine@example.com",
        ])
        self.page = {
            "site": "cake",
            "keyword": "後端",
            "url": "https://example.com/search",
            "matches": [{
                "job_url": "https://example.com/job/1",
                "title": "Backend Engineer",
                "company_name": "ACME",
                "summary": "Build APIs\nMaintain services",
                "matched_fields": ["title", "summary"],
                "matched_terms": ["backend", "API"],
            }],
        }
        self.records = flatten_job_records([self.page], discovered_at="2026-12-01")
        self.crawl.return_value = []
        self.set_appended_records([])

    def set_appended_records(self, records, skipped=0) -> None:
        self.sync.return_value = SheetSyncResult(
            appended_count=len(records), appended_records=records, skipped_count=skipped,
            sheet_name="cake_jobs", spreadsheet_id="sheet-123",
        )

    def run_site(self):
        return _run_site(self.args, "cake", multi_site=False, multi_keyword=False)

    def run_cli(self) -> str:
        output = io.StringIO()
        self.args.site = self.sites[0] if len(self.sites) == 1 else "all"
        with patch("crawler.cli.load_dotenv"), patch(
            "argparse.ArgumentParser.parse_args", return_value=self.args
        ), patch.dict(os.environ, {"ENABLED_SITES": ",".join(self.sites)}), redirect_stdout(output):
            main()
        return output.getvalue()

    def messages(self):
        return [call.args[0] for call in self.server.send_message.call_args_list]

    def assert_alert(self, message, site, keyword, reason) -> None:
        self.assertEqual(message["Subject"], f"[Crawler Alert] {site} {keyword} issues detected")
        self.assertEqual(message["To"], "human@example.com")
        self.assertEqual(message["From"], "crawler@example.com")
        self.assertEqual(message.get_content_type(), "text/plain")
        body = message.get_content()
        self.assertIn(f"Site: {site}", body)
        self.assertIn(f"Keyword: {keyword}", body)
        self.assertIn(reason, body)
        self.assertNotIn('"jobs":', body)

    def test_crawl_failure_sends_only_human_alert_and_raises(self) -> None:
        self.crawl.side_effect = RuntimeError("API unavailable")
        with self.assertRaises(SiteRunFailed) as caught:
            self.run_site()

        summary = caught.exception.summary
        self.assertEqual(summary.error, "API unavailable")
        self.assertTrue(summary.sent_email)
        self.assertFalse(summary.sent_machine_email)
        self.sync.assert_not_called()
        self.assertEqual(len(self.messages()), 1)
        self.assert_alert(self.messages()[0], "cake", "後端", "Site run failed: API unavailable")
        self.server.starttls.assert_called_once()
        self.server.login.assert_called_once_with("operator", "password")

    def test_sheet_failure_sends_only_human_alert(self) -> None:
        self.crawl.return_value = [self.page]
        self.sync.side_effect = RuntimeError("Sheet permission denied")
        with self.assertRaises(SiteRunFailed) as caught:
            self.run_site()

        self.assertEqual(caught.exception.summary.records_found, 1)
        self.assertEqual(len(self.messages()), 1)
        self.assert_alert(self.messages()[0], "cake", "後端", "Sheet permission denied")

    def test_summary_send_failure_attempts_human_alert(self) -> None:
        self.crawl.return_value = [self.page]
        self.set_appended_records(self.records)
        self.args.send_machine_email_notification = False
        self.server.send_message.side_effect = [RuntimeError("summary rejected"), None]
        with self.assertRaises(SiteRunFailed) as caught:
            self.run_site()

        self.assertEqual(caught.exception.summary.error, "summary rejected")
        self.assertEqual(len(self.messages()), 2)
        self.assert_alert(self.messages()[1], "cake", "後端", "summary rejected")
        self.assertFalse(caught.exception.summary.sent_machine_email)

    def test_machine_send_failure_attempts_plain_text_human_alert(self) -> None:
        self.crawl.return_value = [self.page]
        self.set_appended_records(self.records)
        self.server.send_message.side_effect = [RuntimeError("JSON rejected"), None]
        with self.assertRaises(SiteRunFailed) as caught:
            self.run_site()

        self.assertEqual(len(self.messages()), 2)
        self.assertEqual(self.messages()[0]["To"], "machine@example.com")
        self.assert_alert(self.messages()[1], "cake", "後端", "JSON rejected")
        self.assertFalse(caught.exception.summary.sent_machine_email)

    def test_failure_alert_send_error_preserves_original_failure(self) -> None:
        original = RuntimeError("API unavailable")
        self.crawl.side_effect = original
        self.server.send_message.side_effect = RuntimeError("SMTP unavailable")
        with self.assertRaises(SiteRunFailed) as caught:
            self.run_site()

        self.assertIs(caught.exception.__cause__, original)
        self.assertEqual(
            caught.exception.summary.error,
            "API unavailable; failed to send alert: SMTP unavailable",
        )
        self.assertFalse(caught.exception.summary.sent_email)
        self.assertEqual(len(self.messages()), 1)

    def test_empty_exception_message_still_marks_run_failed(self) -> None:
        self.crawl.side_effect = RuntimeError()
        with self.assertRaises(SiteRunFailed) as caught:
            self.run_site()
        self.assertEqual(caught.exception.summary.error, "RuntimeError")
        self.assert_alert(self.messages()[0], "cake", "後端", "RuntimeError")

    def test_multi_site_failure_alerts_and_other_sites_still_run(self) -> None:
        self.sites = ["cake", "104"]
        self.crawl.side_effect = [RuntimeError("cake API failed"), []]
        with self.assertRaises(SystemExit) as caught:
            self.run_cli()

        self.assertEqual(caught.exception.code, 1)
        self.assertEqual([call.args[0].site for call in self.crawl.call_args_list], self.sites)
        self.assertEqual(len(self.messages()), 2)
        self.assert_alert(self.messages()[0], "cake", "後端", "cake API failed")
        self.assert_alert(self.messages()[1], "104", "後端", "0 jobs")

    def test_all_sites_and_keywords_failed_alert_each_and_exit_one(self) -> None:
        self.sites = ["cake", "104"]
        self.args.keyword = None
        self.args.keywords = "後端,全端"
        self.crawl.side_effect = RuntimeError("API unavailable")
        with self.assertRaises(SystemExit) as caught:
            self.run_cli()

        self.assertEqual(caught.exception.code, 1)
        self.assertEqual(self.crawl.call_count, 4)
        self.assertEqual(len(self.messages()), 4)
        for message, (site, keyword) in zip(
            self.messages(), [("cake", "後端"), ("104", "後端"), ("cake", "全端"), ("104", "全端")]
        ):
            self.assert_alert(message, site, keyword, "API unavailable")

    def test_alert_delivery_failure_does_not_stop_other_sites(self) -> None:
        self.sites = ["cake", "104"]
        self.crawl.side_effect = RuntimeError("API unavailable")
        self.server.send_message.side_effect = RuntimeError("SMTP unavailable")
        with self.assertRaises(SystemExit) as caught:
            self.run_cli()
        self.assertEqual(caught.exception.code, 1)
        self.assertEqual(self.crawl.call_count, 2)
        self.assertEqual(len(self.messages()), 2)

    def test_zero_records_sends_only_human_alert(self) -> None:
        summary = self.run_site()
        self.assertEqual(summary.error, "")
        self.assertEqual(summary.records_found, 0)
        self.assertTrue(summary.sent_email)
        self.assertFalse(summary.sent_machine_email)
        self.assertEqual(len(self.messages()), 1)
        self.assert_alert(self.messages()[0], "cake", "後端", "Crawl completed but found 0 jobs.")

    def test_empty_flattened_jobs_sends_zero_result_alert(self) -> None:
        # A fetched page is not itself a job record.
        self.crawl.return_value = [{"site": "cake", "matches": [{"title": "Missing job URL"}]}]
        summary = self.run_site()
        self.assertEqual(summary.crawled_pages, 1)
        self.assertEqual(summary.records_found, 0)
        self.assertEqual(len(self.messages()), 1)
        self.assert_alert(self.messages()[0], "cake", "後端", "0 jobs")

    def test_zero_results_with_issues_sends_one_alert_including_issues(self) -> None:
        self.crawl.return_value = [{"error": "API 403 Forbidden", "url": "https://example.com/search"}]
        summary = self.run_site()
        self.sync.assert_not_called()
        self.assertTrue(summary.sheet_sync_skipped)
        self.assertEqual(summary.error, "")
        self.assertEqual(len(self.messages()), 1)
        self.assert_alert(self.messages()[0], "cake", "後端", "0 jobs")
        self.assertIn("API 403 Forbidden (page: https://example.com/search)", self.messages()[0].get_content())

    def test_zero_results_cli_exits_successfully(self) -> None:
        self.sites = ["cake"]
        output = self.run_cli()
        self.assertIn("sent alert email notification: crawl found 0 jobs.", output)
        self.assertNotIn("skipped email notification", output)
        self.assertEqual(len(self.messages()), 1)

    def test_all_sites_zero_results_cli_exits_successfully(self) -> None:
        self.sites = ["cake", "104"]
        output = self.run_cli()
        self.assertEqual(self.crawl.call_count, 2)
        self.assertEqual(len(self.messages()), 2)
        self.assertNotIn("Providers failed", output)

    def test_notifications_disabled_sends_no_alerts(self) -> None:
        self.args.send_email_notification = False
        self.run_site()
        self.crawl.side_effect = RuntimeError("API unavailable")
        with self.assertRaises(SiteRunFailed):
            self.run_site()
        self.server.send_message.assert_not_called()

    def test_new_jobs_keep_existing_human_and_json_messages(self) -> None:
        self.crawl.return_value = [self.page]
        self.set_appended_records(self.records)
        summary = self.run_site()
        self.assertTrue(summary.sent_email)
        self.assertTrue(summary.sent_machine_email)
        self.assertEqual(len(self.messages()), 2)
        machine, human = self.messages()
        self.assertEqual(machine["Subject"], "[Crawler JSON] cake 後端 new jobs: 1")
        self.assertEqual(machine["To"], "machine@example.com")
        self.assertEqual(machine.get_content_type(), "text/json")
        self.assertEqual(machine.get_content(), _build_json_body(
            "cake", "後端", self.records, "cake_jobs", "sheet-123"
        ) + "\n")
        self.assertEqual(json.loads(machine.get_content())["jobs"], [asdict(self.records[0])])
        self.assertEqual(human["Subject"], "[Crawler] cake 後端 new jobs: 1")
        self.assertEqual(human["To"], "human@example.com")
        self.assertEqual(human.get_content(), _build_plain_text_body(
            "cake", "後端", self.records, "cake_jobs", "sheet-123"
        ))

    def test_deduped_only_records_send_no_email(self) -> None:
        self.crawl.return_value = [self.page]
        self.set_appended_records([], skipped=1)
        summary = self.run_site()
        self.assertEqual(summary.records_found, 1)
        self.assertEqual(summary.appended_count, 0)
        self.assertEqual(summary.skipped_count, 1)
        self.assertFalse(summary.sent_email)
        self.assertFalse(summary.sent_machine_email)
        self.server.send_message.assert_not_called()

    def test_existing_issue_alert_with_deduped_records_is_preserved(self) -> None:
        self.crawl.return_value = [self.page, {"error": "Page 2 timed out"}]
        self.set_appended_records([], skipped=1)
        summary = self.run_site()
        self.assertEqual(summary.records_found, 1)
        self.assertEqual(len(self.messages()), 1)
        self.assert_alert(self.messages()[0], "cake", "後端", "Page 2 timed out")
        self.assertNotIn("found 0 jobs", self.messages()[0].get_content())

    def test_partial_new_records_keep_issue_alert_and_json(self) -> None:
        self.crawl.return_value = [self.page, {"error": "Page 2 timed out"}]
        self.set_appended_records(self.records)
        summary = self.run_site()
        self.assertEqual(len(self.messages()), 2)
        self.assertTrue(summary.sent_machine_email)
        machine, human = self.messages()
        self.assertEqual(machine["Subject"], "[Crawler JSON] cake 後端 new jobs: 1")
        self.assertEqual(json.loads(machine.get_content())["jobs"], [asdict(self.records[0])])
        self.assert_alert(human, "cake", "後端", "Page 2 timed out")
        self.assertIn("1. Backend Engineer", human.get_content())


if __name__ == "__main__":
    unittest.main()
