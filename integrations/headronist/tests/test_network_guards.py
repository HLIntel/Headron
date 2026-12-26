import unittest
from unittest import mock

from headronist import reference, visual


class VisionEndpointTests(unittest.TestCase):
    def test_rejects_plain_http_off_loopback(self):
        for endpoint in ("http://vision.example.com/v1", "ftp://vision.example.com", "vision.example.com"):
            with self.assertRaisesRegex(ValueError, "HTTPS"):
                visual.vision_review([], endpoint, "m", "k")

    def test_allows_https_and_loopback_http_past_the_scheme_check(self):
        for endpoint in ("https://vision.example.com/v1", "http://127.0.0.1:8080", "http://localhost:1234"):
            with self.assertRaisesRegex(ValueError, "Every screenshot path must exist"):
                visual.vision_review(["/nonexistent.png"], endpoint, "m", "k")


class ReferenceRedirectTests(unittest.TestCase):
    def test_redirect_to_non_http_scheme_is_refused(self):
        handler = reference._HttpOnlyRedirects()
        req = mock.Mock()
        for target in ("file:///etc/passwd", "ftp://example.com/x"):
            with self.assertRaisesRegex(ValueError, "non-HTTP"):
                handler.redirect_request(req, None, 302, "Found", {}, target)

    def test_network_stays_opt_in(self):
        with self.assertRaisesRegex(ValueError, "allow-network"):
            reference.read_source("https://example.com")


if __name__ == "__main__":
    unittest.main()
