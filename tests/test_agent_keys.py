"""python3 -m unittest discover -s tests  (from the repository root)"""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="agentbook-test-"))
os.environ.setdefault("MCP_KEYS", "hermes:" + "k" * 40)

import ledger  # noqa: E402
import server  # noqa: E402
import tools  # noqa: E402
from ledger import Refused  # noqa: E402


class AgentKeys(unittest.TestCase):
    def setUp(self):
        self.b = ledger.book("keys-test")
        server.KEYS = {"k" * 40: ("hermes", "keys-test")}

    def test_a_key_made_on_the_page_reaches_its_book_and_is_shown_once(self):
        made = server.t_agent_keys(self.b, {"action": "create", "name": "claude"}, tools.PERSON)
        key = made["key"]
        self.assertTrue(key.startswith("ab_keys-test_") and len(key) == len("ab_keys-test_") + 48)
        self.assertEqual(server.who("Bearer " + key), ("claude", self.b))
        listed = server.t_agent_keys(self.b, {}, tools.PERSON)
        self.assertEqual([k["name"] for k in listed["keys"]], ["claude"])
        self.assertNotIn(key, repr(listed))  # only a hint and a hash are kept
        self.assertIsNotNone(listed["keys"][0]["last_used"])
        self.assertEqual([k["name"] for k in listed["operator_keys"]], ["hermes"])
        self.assertEqual(self.b.history(5)[0]["action"], "agent_key_created")

    def test_names_are_unique_and_only_the_person_makes_keys(self):
        with self.assertRaises(Refused):
            server.t_agent_keys(self.b, {"action": "create", "name": "Hermes"}, tools.PERSON)  # the operator's name
        with self.assertRaises(Refused):
            server.t_agent_keys(self.b, {"action": "create", "name": "x"}, "hermes")
        with self.assertRaises(Refused):
            server.t_agent_keys(self.b, {"action": "create", "name": "<script>"}, tools.PERSON)
        self.assertNotIn("agent_keys", server.BY_NAME)  # not an MCP tool

    def test_a_revoked_or_wrong_key_reaches_nothing(self):
        key = server.t_agent_keys(self.b, {"action": "create", "name": "cursor"}, tools.PERSON)["key"]
        kid = server.t_agent_keys(self.b, {}, tools.PERSON)["keys"][-1]["id"]
        server.t_agent_keys(self.b, {"action": "revoke", "key_id": kid}, tools.PERSON)
        self.assertIsNone(server.who("Bearer " + key))
        self.assertIsNone(server.who("Bearer " + key[:-1] + ("0" if key[-1] != "0" else "1")))
        self.assertIsNone(server.who("Bearer ab_no-such-book_" + "0" * 48))
        self.assertNotIn("no-such-book", ledger.BOOKS)  # a key never makes a book
        # the same name may be given a new key once the old one is revoked
        self.assertTrue(server.t_agent_keys(self.b, {"action": "create", "name": "cursor"}, tools.PERSON)["key"])


if __name__ == "__main__":
    unittest.main()
