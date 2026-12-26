"""AGENT_UNLOCK: the person's choices stay the person's, unless the operator opens them to agents by name."""
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())

import ledger  # noqa: E402
import tools  # noqa: E402
from ledger import Refused  # noqa: E402

T = {t[0]: t[1] for t in tools.TOOLS} | {t[0]: t[1] for t in tools.PERSON_TOOLS}
ROOT = os.path.join(os.path.dirname(__file__), "..")


class Unlock(unittest.TestCase):
    def setUp(self):
        self.b = ledger.Book("ul", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
        self.addCleanup(setattr, tools, "UNLOCK", set(tools.UNLOCK))
        self.addCleanup(setattr, tools, "UNLOCK_BOOKS", dict(tools.UNLOCK_BOOKS))

    def test_true_and_false_read_as_all_and_none(self):
        self.assertEqual(tools.parse_unlock("true"), (set(tools.LOCKS), []))
        self.assertEqual(tools.parse_unlock("ON"), (set(tools.LOCKS), []))
        self.assertEqual(tools.parse_unlock("false"), (set(), []))

    def test_parsing(self):
        self.assertEqual(tools.parse_unlock(""), (set(), []))
        self.assertEqual(tools.parse_unlock(" Mileage_Rates , reopen_month "), ({"mileage_rates", "reopen_month"}, []))
        self.assertEqual(tools.parse_unlock("all"), (set(tools.LOCKS), []))
        self.assertEqual(tools.parse_unlock("mileage_rates,everything"), ({"mileage_rates"}, ["everything"]))

    def test_locked_by_default_and_opened_one_by_one(self):
        tools.UNLOCK = set()
        for args in ({"action": "set", "agent_posting": "draft"}, {"action": "set", "expense_approval": "agent"}):
            with self.assertRaises(Refused):
                T["manage_book_settings"](self.b, args, "hermes")
        with self.assertRaises(Refused):
            T["manage_expense_rate"](self.b, {"action": "set", "key": "own_car", "cents_per_mil": 1800}, "hermes")
        with self.assertRaises(Refused):
            T["reopen_accounting_period"](self.b, {"month": "2026-01", "reason": "x"}, "hermes")
        self.assertNotIn("unlocked_for_agents", T["agent_context"](self.b, {}, "hermes"))

        tools.UNLOCK = {"expense_approval", "mileage_rates"}
        T["manage_book_settings"](self.b, {"action": "set", "expense_approval": "agent"}, "hermes")
        self.assertEqual(self.b.setting("expense_approval"), "agent")
        T["manage_expense_rate"](self.b, {"action": "set", "key": "own_car", "cents_per_mil": 1800}, "hermes")
        with self.assertRaises(Refused):  # not opened
            T["manage_book_settings"](self.b, {"action": "set", "agent_posting": "draft"}, "hermes")
        self.assertEqual(set(T["agent_context"](self.b, {}, "hermes")["unlocked_for_agents"]), {"expense_approval", "mileage_rates"})

    def test_agent_keys_by_an_agent_only_when_opened(self):
        import server
        tools.UNLOCK = set()
        with self.assertRaises(Refused):
            server.t_agent_keys(self.b, {"action": "create", "name": "helper"}, "hermes")
        tools.UNLOCK = {"agent_keys"}
        made = server.t_agent_keys(self.b, {"action": "create", "name": "helper"}, "hermes")
        self.assertTrue(made["key"].startswith("ab_ul_"))
        self.assertEqual(self.b.q1("SELECT created_by FROM agent_keys WHERE name='helper'")[0], "hermes")
        self.assertEqual(server.t_agent_keys(self.b, {"action": "list"}, "hermes")["unlocked"], ["agent_keys"])

    def test_per_book(self):
        A = set(tools.LOCKS)
        self.assertEqual(tools.parse_unlock_env("all"), (A, {}, []))
        self.assertEqual(tools.parse_unlock_env("mileage_rates,reopen_month"), ({"mileage_rates", "reopen_month"}, {}, []))
        self.assertEqual(tools.parse_unlock_env("main:all; liteit:reopen_month,agent_posting"),
                         (set(), {"main": A, "liteit": {"reopen_month", "agent_posting"}}, []))
        self.assertEqual(tools.parse_unlock_env("all liteit:none"), (A, {"liteit": set()}, []))
        self.assertEqual(tools.parse_unlock_env("main:everything"), (set(), {"main": set()}, ["everything"]))

    def test_a_book_of_its_own_gets_exactly_its_list(self):
        other = ledger.Book("real", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
        tools.UNLOCK, tools.UNLOCK_BOOKS = set(tools.LOCKS), {"real": set()}  # AGENT_UNLOCK="all; real:none"
        T["manage_expense_rate"](self.b, {"action": "set", "key": "own_car", "cents_per_mil": 1800}, "hermes")
        with self.assertRaises(Refused):
            T["manage_expense_rate"](other, {"action": "set", "key": "own_car", "cents_per_mil": 1800}, "hermes")
        with self.assertRaises(Refused):
            T["manage_book_settings"](other, {"action": "set", "agent_posting": "draft"}, "hermes")
        self.assertNotIn("unlocked_for_agents", T["agent_context"](other, {}, "hermes"))
        self.assertEqual(len(T["agent_context"](self.b, {}, "hermes")["unlocked_for_agents"]), len(tools.LOCKS))
        T["manage_expense_rate"](other, {"action": "set", "key": "own_car", "cents_per_mil": 1800}, tools.PERSON)  # the person still may

    def test_the_server_offers_the_tools_only_when_opened(self):
        code = "import server; print(sorted(t[0] for t in server.TOOLS if t[0] in ('manage_agent_keys', 'reopen_accounting_period')))"
        def run(v):
            env = dict(os.environ, AGENT_UNLOCK=v, DATA_DIR=tempfile.mkdtemp())
            return subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True).stdout.strip()
        self.assertEqual(run(""), "['reopen_accounting_period']")  # offered; asks the person, or is refused
        self.assertEqual(run("reopen_month"), "['reopen_accounting_period']")
        self.assertEqual(run("all"), "['manage_agent_keys', 'reopen_accounting_period']")
        self.assertEqual(run("liteit:reopen_month"), "['reopen_accounting_period']")  # offered; refused in other books


if __name__ == "__main__":
    unittest.main()
