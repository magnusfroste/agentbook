"""The page's language is the book's own choice first, and the settings say which country's rules the book follows."""
import os
import sys
import tempfile
import threading
import unittest
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="agentbook-test-"))
os.environ.setdefault("MCP_KEYS", "hermes:" + "k" * 40)

import ledger  # noqa: E402
import server  # noqa: E402
import tools  # noqa: E402
from ledger import Refused  # noqa: E402

T = {t[0]: t[1] for t in tools.TOOLS}


class Language(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.operator, server.OPERATOR = server.OPERATOR, server.OPERATOR or "o" * 40
        cls.b = ledger.Book("lang")
        ledger.BOOKS["lang"] = cls.b
        cls.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        ledger.BOOKS.pop("lang")
        server.OPERATOR = cls.operator

    def page(self, browser):
        cookie = "book=" + server.sign("s", "lang", server.book_code("lang")[:12], seconds=60)
        r = urllib.request.Request(f"http://127.0.0.1:{self.httpd.server_port}/book", headers={"Cookie": cookie, "Accept-Language": browser})
        return urllib.request.urlopen(r).read().decode().split('lang="')[1][:2]

    def test_the_books_choice_comes_before_the_browsers(self):
        self.assertEqual([self.page(x) for x in ("sv-SE,sv;q=0.9", "en-GB", "de-DE")], ["sv", "en", "en"])
        for lang in ("sv", "en"):
            T["manage_book_settings"](self.b, {"action": "set", "language": lang}, "person")
            self.assertEqual([self.page(x) for x in ("sv-SE", "en-GB", "de-DE")], [lang] * 3)
        T["manage_book_settings"](self.b, {"action": "set", "language": ""}, "person")
        self.assertEqual(self.page("sv-SE"), "sv")
        with self.assertRaises(Refused):
            T["manage_book_settings"](self.b, {"action": "set", "language": "de"}, "person")

    def test_the_settings_say_what_the_book_runs_on(self):
        p = T["manage_book_settings"](self.b, {"action": "get"}, "a")["accounting_pack"]
        self.assertEqual((p["id"], p["country"], p["chart"], p["accounts"], p["accounts_added"]), ("se-bas2024", "SE", "BAS 2024", 1262, 0))
        self.b.add_account("5999", "Eget konto", "expense", "", None, "a")
        self.assertEqual(self.b.pack()["accounts_added"], 1)
        self.assertEqual(T["agent_context"](self.b, {}, "a")["accounting_pack"], "se-bas2024")


if __name__ == "__main__":
    unittest.main()
