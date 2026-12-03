import errno
import socket
import unittest
from io import BytesIO, StringIO
from unittest.mock import Mock, call, patch
from urllib.error import HTTPError, URLError

from crawler.core.http_retry import request_with_retry


class HttpRetryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.sleep = self.enterContext(patch("crawler.core.http_retry.time.sleep"))
        self.jitter = self.enterContext(
            patch("crawler.core.http_retry.random.uniform", return_value=0.125)
        )
        self.stderr = self.enterContext(patch("sys.stderr", new_callable=StringIO))

    def http_error(self, code: int, headers=None) -> HTTPError:
        return HTTPError(
            "https://user:password@example.com/path?token=secret",
            code,
            "private error message",
            headers,
            BytesIO(b"private body"),
        )

    def test_succeed_first_try(self) -> None:
        result = object()
        request = Mock(return_value=result)
        self.assertIs(request_with_retry(request), result)
        request.assert_called_once_with()
        self.sleep.assert_not_called()
        self.jitter.assert_not_called()
        self.assertEqual(self.stderr.getvalue(), "")

    def test_retry_timeout_then_succeed(self) -> None:
        request = Mock(side_effect=[socket.timeout("timed out"), "ok"])
        self.assertEqual(request_with_retry(request), "ok")
        self.assertEqual(request.call_count, 2)
        self.sleep.assert_called_once_with(1.125)

    def test_retry_503_then_succeed_and_close_error_response(self) -> None:
        error = self.http_error(503)
        request = Mock(side_effect=[error, "ok"])
        self.assertEqual(request_with_retry(request), "ok")
        self.assertEqual(request.call_count, 2)
        self.assertTrue(error.fp.closed)
        self.sleep.assert_called_once_with(1.125)

    def test_retry_url_error_then_succeed(self) -> None:
        request = Mock(side_effect=[URLError("dns failure"), "ok"])
        self.assertEqual(request_with_retry(request), "ok")
        self.assertEqual(request.call_count, 2)
        self.sleep.assert_called_once_with(1.125)

    def test_retry_transient_network_os_errors(self) -> None:
        for error in (
            ConnectionError("connection lost"),
            OSError(errno.ENETUNREACH, "network unreachable"),
            OSError("network error"),
            socket.gaierror(socket.EAI_AGAIN, "temporary DNS failure"),
        ):
            with self.subTest(error=error):
                request = Mock(side_effect=[error, "ok"])
                self.assertEqual(request_with_retry(request), "ok")
                self.assertEqual(request.call_count, 2)

    def test_give_up_with_original_final_error(self) -> None:
        error = URLError("final failure")
        request = Mock(side_effect=[TimeoutError(), ConnectionError(), error])
        with self.assertRaises(URLError) as caught:
            request_with_retry(request)
        self.assertIs(caught.exception, error)
        self.assertEqual(request.call_count, 3)
        self.assertEqual(self.sleep.call_args_list, [call(1.125), call(2.125)])
        self.assertEqual(len(self.stderr.getvalue().splitlines()), 2)

    def test_give_up_with_original_http_error_body_intact(self) -> None:
        error = self.http_error(503)
        request = Mock(side_effect=[self.http_error(503), self.http_error(503), error])
        with self.assertRaises(HTTPError) as caught:
            request_with_retry(request)
        self.assertIs(caught.exception, error)
        self.assertEqual(error.read(), b"private body")
        error.close()

    def test_do_not_retry_other_4xx(self) -> None:
        for code in (400, 401, 403, 404, 408):
            with self.subTest(code=code):
                error = self.http_error(code)
                request = Mock(side_effect=error)
                with self.assertRaises(HTTPError) as caught:
                    request_with_retry(request)
                self.assertIs(caught.exception, error)
                request.assert_called_once_with()
                error.close()
        self.sleep.assert_not_called()

    def test_do_not_retry_permanent_os_or_application_errors(self) -> None:
        for error in (PermissionError(errno.EACCES, "denied"), ValueError("bad JSON")):
            with self.subTest(error=error):
                request = Mock(side_effect=error)
                with self.assertRaises(type(error)) as caught:
                    request_with_retry(request)
                self.assertIs(caught.exception, error)
                request.assert_called_once_with()
        self.sleep.assert_not_called()

    def test_backoff_grows_and_is_capped_including_jitter(self) -> None:
        request = Mock(side_effect=[TimeoutError()] * 5 + ["ok"])
        self.assertEqual(request_with_retry(request, max_attempts=6), "ok")
        self.assertEqual(
            self.sleep.call_args_list,
            [call(1.125), call(2.125), call(4.125), call(8.0), call(8.0)],
        )

    def test_retry_after_honoured_for_429_and_503_and_capped(self) -> None:
        for code, value, expected in ((429, "5", 5.0), (503, "120", 8.0)):
            with self.subTest(code=code, value=value):
                self.sleep.reset_mock()
                request = Mock(side_effect=[self.http_error(code, {"Retry-After": value}), "ok"])
                self.assertEqual(request_with_retry(request), "ok")
                self.sleep.assert_called_once_with(expected)

    @patch("crawler.core.http_retry.time.time", return_value=0)
    def test_retry_after_http_date_honoured(self, _time) -> None:
        request = Mock(side_effect=[self.http_error(503, {
            "Retry-After": "Thu, 01 Jan 1970 00:00:06 GMT",
        }), "ok"])
        self.assertEqual(request_with_retry(request), "ok")
        self.sleep.assert_called_once_with(6.0)

    def test_invalid_or_short_retry_after_falls_back_to_backoff(self) -> None:
        for value in ("invalid", "-3", "0"):
            with self.subTest(value=value):
                self.sleep.reset_mock()
                request = Mock(side_effect=[self.http_error(503, {"Retry-After": value}), "ok"])
                self.assertEqual(request_with_retry(request), "ok")
                self.sleep.assert_called_once_with(1.125)

    def test_sleep_and_jitter_can_be_injected(self) -> None:
        sleep = Mock()
        jitter = Mock(return_value=0.2)
        request = Mock(side_effect=[TimeoutError(), "ok"])
        self.assertEqual(request_with_retry(request, sleep=sleep, jitter=jitter), "ok")
        sleep.assert_called_once_with(1.2)
        jitter.assert_called_once_with()
        self.sleep.assert_not_called()
        self.jitter.assert_not_called()

    def test_one_attempt_does_not_sleep(self) -> None:
        error = TimeoutError("failed")
        request = Mock(side_effect=error)
        with self.assertRaises(TimeoutError) as caught:
            request_with_retry(request, max_attempts=1)
        self.assertIs(caught.exception, error)
        request.assert_called_once_with()
        self.sleep.assert_not_called()

    def test_log_is_one_line_without_secrets(self) -> None:
        request_with_retry(Mock(side_effect=[self.http_error(503), "ok"]))
        self.assertEqual(self.stderr.getvalue(), "HTTP retry 2/3 in 1.12s (HTTPError)\n")


if __name__ == "__main__":
    unittest.main()
