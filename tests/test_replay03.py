import unittest
from abstract.replay import previous, record


class ReplayTests(unittest.TestCase):
    def test_replay_is_deterministic_bounded_and_conditional(self):
        src = "給到 數 = 0。\n一直 數 < 8 就\n數 += 1。\n銳評 數。\n收。"
        options = dict(breakpoints=[4], condition="數 == 7",maximum=7)
        first = record(src, **options)
        self.assertEqual(first,record(src,**options))
        self.assertEqual(len(first["events"]),7)
        self.assertGreater(first["total"],7)
        stop = previous(first["events"],7,True)
        self.assertEqual(first["events"][stop]["variables"]["數"],"7")
        self.assertIsNotNone(previous(first["events"],stop))

    def test_replay_disables_clock_and_prevents_effectful_conditions(self):
        report=record("搖人 時間。銳評 時間::現在（）。")
        self.assertEqual(report["diagnostic"]["code"],"E3002")
        report=record("銳評 1。",breakpoints=[1],condition="等你說（）")
        self.assertEqual(report["diagnostic"]["code"],"E3002")
