"""The book switcher: a browser switches only between the books it has opened (all, with OPERATOR_TOKEN)."""
import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.parse
from http.server import ThreadingHTTPServer

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="agentbook-test-"))
os.environ.setdefault("MCP_KEYS", "hermes:" + "k" * 40)

import ledger  # noqa: E402
import server  # noqa: E402


class Browser:
    def __init__(self, port):
        self.port, self.jar = port, {}

    def go(self, method, path, body=None, form=False):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Cookie": "; ".join(f"{k}={v}" for k, v in self.jar.items()), "X-Book": "1"}
        if body is not None:
            body = urllib.parse.urlencode(body) if form else json.dumps(body)
            headers["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
        c.request(method, path, body=body, headers=headers)
        r = c.getresponse()
        data = r.read()
        for v in r.headers.get_all("Set-Cookie") or []:
            name, _, rest = v.partition("=")
            value = rest.split(";")[0]
            if "Max-Age=0" in v:
                self.jar.pop(name, None)
            else:
                self.jar[name] = value
        return r.status, data

    def books(self):
        s, d = self.go("POST", "/books", {})
        return s, sorted(b["book"] for b in json.loads(d)["books"]) if s == 200 else None


class BookSwitch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server.OPERATOR = "o" * 40
        for slug in ("sw-a", "sw-b", "sw-c"):
            ledger.book(slug).set_settings({"company_name": slug.upper()}, by="test")
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.port = cls.httpd.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def test_switches_only_between_books_this_browser_opened(self):
        br = Browser(self.port)
        self.assertEqual(br.go("GET", "/b/" + server.book_code("sw-a"))[0], 303)
        self.assertEqual(br.books(), (200, ["sw-a"]))
        br.go("GET", "/b/" + server.book_code("sw-b"))
        self.assertEqual(br.books(), (200, ["sw-a", "sw-b"]))
        self.assertEqual(br.go("POST", "/switch", {"book": "sw-c"})[0], 404)  # never opened here
        self.assertEqual(br.go("POST", "/switch", {"book": "sw-a"})[0], 200)
        s, d = br.go("POST", "/api/agent_context", {})
        self.assertEqual(json.loads(d)["book"], "sw-a")
        self.assertEqual(br.books(), (200, ["sw-a", "sw-b"]))
        # another browser with only b's link cannot reach a
        other = Browser(self.port)
        other.go("GET", "/b/" + server.book_code("sw-b"))
        self.assertEqual(other.go("POST", "/switch", {"book": "sw-a"})[0], 404)
        # signing out forgets the books too
        br.go("POST", "/logout", {})
        self.assertEqual(br.go("POST", "/books", {})[0], 401)

    def test_the_operator_token_opens_every_book(self):
        br = Browser(self.port)
        self.assertEqual(br.go("POST", "/open", {"code": "o" * 40}, form=True)[0], 200)
        br.go("GET", "/b/" + server.book_code("sw-c"))
        s, books = br.books()
        self.assertTrue({"sw-a", "sw-b", "sw-c"} <= set(books))
        self.assertEqual(br.go("POST", "/switch", {"book": "sw-a"})[0], 200)

    def test_no_session_no_list_and_a_forged_cookie_is_ignored(self):
        br = Browser(self.port)
        self.assertEqual(br.go("POST", "/books", {})[0], 401)
        br.go("GET", "/b/" + server.book_code("sw-a"))
        br.jar["books"] = "eyJrIn0.forged"
        self.assertEqual(br.books(), (200, ["sw-a"]))
        self.assertEqual(br.go("POST", "/switch", {"book": "sw-b"})[0], 404)


if __name__ == "__main__":
    unittest.main()
