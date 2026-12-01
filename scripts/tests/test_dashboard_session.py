# SPDX-License-Identifier: GPL-3.0-or-later
"""The local dashboard refuses requests from other sites (CSRF, DNS rebinding)."""
import http.client
import json
import threading
import unittest
from http.server import ThreadingHTTPServer

from scripts.dashboard import session
from scripts.dashboard.handler import DashboardHandler

TOKEN = "c" * 64


class DashboardSessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), DashboardHandler)
        cls.server.dashboard_token = TOKEN
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def request(self, method, path, headers=None, body=None, cookie=True):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        sent = {"Host": f"127.0.0.1:{self.port}"}
        if cookie:
            sent["Cookie"] = f"genein_session={TOKEN}"
        sent.update(headers or {})
        try:
            connection.request(method, path, body=body, headers=sent)
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def test_valid_session_reads_the_api_and_gets_security_headers(self):
        status, headers, _ = self.request("GET", "/api/samples")
        self.assertEqual(status, 200)
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])

    def test_missing_or_wrong_cookie_is_refused(self):
        self.assertEqual(self.request("GET", "/api/samples", cookie=False)[0], 403)
        self.assertEqual(self.request("GET", "/api/samples", cookie=False, headers={"Cookie": "genein_session=" + "d" * 64})[0], 403)

    def test_forged_host_is_refused_even_with_cookie(self):
        status, _, _ = self.request("GET", "/api/config/env", headers={"Host": f"rebind.attacker.example:{self.port}"})
        self.assertEqual(status, 403)

    def test_cross_site_post_is_refused(self):
        body = json.dumps({"config": {"THREADS": "3"}})
        for headers in ({"Origin": "https://attacker.example", "Content-Type": "application/json"},
                        {"Sec-Fetch-Site": "cross-site", "Content-Type": "application/json"}):
            with self.subTest(headers=headers):
                self.assertEqual(self.request("POST", "/api/config/env", headers=headers, body=body)[0], 403)

    def test_simple_request_content_types_are_refused(self):
        body = json.dumps({"config": {"THREADS": "3"}})
        status, _, _ = self.request("POST", "/api/config/env", headers={"Content-Type": "text/plain;charset=UTF-8"}, body=body)
        self.assertEqual(status, 415)

    def test_token_in_url_becomes_cookie_and_is_removed_from_address(self):
        status, headers, _ = self.request("GET", f"/?t={TOKEN}", cookie=False)
        self.assertEqual(status, 303)
        self.assertEqual(headers["Location"], "/")
        cookie = headers["Set-Cookie"]
        for attribute in ("HttpOnly", "SameSite=Strict", f"genein_session={TOKEN}"):
            self.assertIn(attribute, cookie)
        self.assertEqual(self.request("GET", "/?t=" + "e" * 64, cookie=False)[0], 403)

    def test_session_helpers(self):
        self.assertTrue(session.request_origin_ok({"Host": "localhost:9"}, 9))
        self.assertFalse(session.request_origin_ok({"Host": "127.0.0.1:9", "Origin": "http://127.0.0.1:10"}, 9))
        self.assertFalse(session.token_matches(None, TOKEN))
        self.assertFalse(session.token_matches(TOKEN, None))
        self.assertTrue(session.is_json_content_type("application/json; charset=utf-8"))
        self.assertFalse(session.is_json_content_type("text/plain"))


if __name__ == "__main__":
    unittest.main()
