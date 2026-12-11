import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "web"))
import server  # noqa: E402
from server import kstock as k  # noqa: E402

BARS = [k.Bar("2026-12-09", 1, 3, 1, 2, 10), k.Bar("2026-12-10", 2, 5, 2, 4, 20)]


class Web(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.saved = dict(k.SOURCES)
        k.SOURCES.clear()
        k.SOURCES.update(fake=lambda *a: BARS, daum=lambda *a: BARS)
        cls.srv = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        k.SOURCES.clear()
        k.SOURCES.update(cls.saved)

    def get(self, path):
        try:
            with urllib.request.urlopen(self.base + path) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_ohlc_and_cache(self):
        st, body = self.get("/api/ohlc?stock=005930&days=1")
        d = json.loads(body)
        self.assertEqual(st, 200)
        self.assertEqual(d["bars"][0]["close"], 4)
        self.assertEqual(d["prev_close"], 2)
        self.assertFalse(d["cached"])
        self.assertTrue(json.loads(self.get("/api/ohlc?stock=005930&days=1")[1])["cached"])

    def test_errors(self):
        self.assertEqual(self.get("/api/ohlc")[0], 400)
        self.assertEqual(self.get("/api/ohlc?stock=005930&sources=nope")[0], 400)
        self.assertEqual(self.get("/nope")[0], 404)

    def test_compare_and_index(self):
        d = json.loads(self.get("/api/compare?stock=005930&days=2")[1])
        self.assertEqual(d["mismatches"], [])
        st, body = self.get("/")
        self.assertEqual(st, 200)
        self.assertIn("stockWin".encode(), body)


if __name__ == "__main__":
    unittest.main()
