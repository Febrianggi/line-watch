"""python -m unittest"""
import tempfile, unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

import core, spc


def arl(names, shift, runs=4000, length=3000):
    """Average run length: subgroups until the first alarm, limits known."""
    f = spc.flags(np.random.default_rng(1).normal(shift, 1, (runs, length)))
    hit = np.any([f[n] for n in names], axis=0)
    return np.where(hit.any(axis=1), hit.argmax(axis=1) + 1, length).mean()


ALL = ("WE1", "WE2", "WE3", "WE4")


class Rules(unittest.TestCase):
    def test_each_rule_fires_at_the_right_point(self):
        for name, z, at in (("WE1", [0, 0, 3.1], 2), ("WE2", [2.1, 0, 2.1], 2), ("WE3", [1.1, 1.1, 0, 1.1, 1.1], 4),
                            ("WE4", [.1] * 8, 7)):
            f = spc.flags(np.array(z))[name]
            self.assertEqual(list(np.flatnonzero(f)), [at], name)

    def test_opposite_sides_do_not_count_together(self):
        self.assertFalse(spc.flags(np.array([2.1, 0, -2.1]))["WE2"].any())

    def test_run_length_matches_theory(self):
        # Rule 1 alone: exact 370.4 and 43.9. All four rules: 91.75 and 9.22 (Champ and Woodall, 1987).
        for names, shift, want in ((("WE1",), 0, 370.4), (ALL, 0, 91.75), (("WE1",), 1, 43.9), (ALL, 1, 9.22)):
            got = arl(names, shift)
            print(f"ARL {'+'.join(names):16} shift {shift} sigma: {got:6.1f} (theory {want})")
            self.assertAlmostEqual(got / want, 1, delta=.06)

    def test_individuals_chart(self):
        a = spc.analyze([[v] for v in [0, 1] * 13 + [9]])
        self.assertAlmostEqual(a["ucl"] - a["cl"], 3 / 1.128)
        self.assertEqual(a["rules"][-1], ["WE1", "R1"])


class Signal(unittest.TestCase):
    def test_change_not_level(self):
        """The rate level drifts, so it alarms almost always. The monthly change does not."""
        level = change = n = m = 0
        for unit, code in core.SYSTEMS.items():
            for x, kind in ((core.RATES["rates"][code], "level"), (core.system_signal(unit)[1], "change")):
                hits = [bool(r) for r in spc.analyze([[v] for v in x])["rules"][spc.BASELINE:]]
                if kind == "level":
                    level, n = level + sum(hits), n + len(hits)
                else:
                    change, m = change + sum(hits), m + len(hits)
        print(f"months with an alarm: level {level}/{n}, change {change}/{m}")
        self.assertGreater(level / n, .9)
        self.assertLess(change / m, .1)


class Flow(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        core.DB = Path(self.dir.name) / "t.db"
        core.seed()

    def tearDown(self):
        self.dir.cleanup()

    def test_alert_once_per_episode(self):
        first = {a["line"]: a for a in core.alerts()}
        self.assertEqual(set(first), {"B", "C"})
        b = first["B"]
        core.add_report("ok", "B", rules=b["rules"], sample_id=b["sample_id"])
        self.assertEqual({a["line"] for a in core.alerts()}, {"C"})

    def test_analysis_runs_only_for_new_data(self):
        first = core.load("A")
        with patch.object(spc, "analyze", wraps=spc.analyze) as analyze:
            self.assertEqual(core.load("A")["ts"], first["ts"])
            self.assertEqual(analyze.call_count, 0)
            core.add_sample("A")
            self.assertEqual(len(core.load("A")["ts"]), len(first["ts"]) + 1)
            self.assertEqual(analyze.call_count, 1)
            core.reset()
            self.assertGreater(core.load("A")["id"][0], first["id"][-1])
            self.assertEqual(analyze.call_count, 2)

    def test_changing_a_result_keeps_the_cache(self):
        first = core.load("A")
        expected = len(first["ts"])
        first["ts"].append("changed")
        first["rules"][-1].append("changed")
        again = core.load("A")
        self.assertEqual(len(again["ts"]), expected)
        self.assertNotIn("changed", again["rules"][-1])

    def test_replay_real_months(self):
        self.assertTrue(core.add_sample("S1"))
        self.assertIn("S1", {a["line"] for a in core.alerts()})
        for _ in range(20):
            more = core.add_sample("S1")
        self.assertFalse(more)
        self.assertEqual(core.load("S1")["ts"][-1], core.RATES["dates"][-1])

    def test_api_hands_out_one_alarm_at_a_time(self):
        import api
        api.claimed.clear()
        self.assertEqual([[a["line"] for a in api.alerts()] for _ in range(3)], [["B"], ["C"], []])

    def test_agent_cannot_approve_and_does_not_duplicate(self):
        core.add_action("B", "Cek pengisi", "drift")
        core.add_action("B", "Cek pengisi", "drift")
        self.assertEqual([a["status"] for a in core.rows("action")], ["menunggu"])

    def test_unknown_numbers(self):
        cl = core.summary("A")["garis_tengah"]
        self.assertEqual(core.unknown_numbers(f"Garis tengah {cl:.2f}".replace(".", ","), "A"), [])
        self.assertEqual(core.unknown_numbers("Rata-rata 512,34 gram", "A"), ["512,34"])


if __name__ == "__main__":
    unittest.main()
