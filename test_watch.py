import unittest
from watch import decide, fresh_state, DOWN_AFTER, MAX_PER_DAY
T0 = 1796529600.0  # 06/12/2026 06:00 Israel

class W(unittest.TestCase):
    def test_not_connected(self):
        st, m, _ = decide({}, None, T0); self.assertEqual(m, []); self.assertFalse(st["down"])
    def test_alive(self):
        st, m, _ = decide({"at": T0 - 600, "on": True}, None, T0); self.assertEqual(m, []); self.assertFalse(st["down"])
    def test_down_once(self):
        hb = {"at": T0 - DOWN_AFTER - 60, "on": True}
        st, m, _ = decide(hb, None, T0); self.assertEqual(len(m), 1); self.assertTrue(st["down"]); self.assertIn("לא מדווח", m[0])
        for k in range(1, 30):  # every 10 minutes for 5 hours: no more messages
            st, m, _ = decide(hb, st, T0 + k * 600); self.assertEqual(m, [])
    def test_remind_1h(self):
        hb = {"at": T0 - DOWN_AFTER - 60, "on": True}
        st, _, _ = decide(hb, None, T0)
        st, m, a = decide(hb, st, T0 + 300, [("c1", "wd:1h")]); self.assertEqual(m, []); self.assertEqual(len(a), 1)
        st, m, a = decide(hb, st, T0 + 600, [("c1", "wd:1h")]); self.assertEqual(a, [])   # same press seen again — ignored
        st, m, _ = decide(hb, st, T0 + 3000); self.assertEqual(m, [])
        st, m, _ = decide(hb, st, T0 + 300 + 3600 + 10); self.assertEqual(len(m), 1); self.assertIn("עדיין", m[0])
        st, m, _ = decide(hb, st, T0 + 300 + 7200); self.assertEqual(m, [])
    def test_quiet_until_back(self):
        hb = {"at": T0 - DOWN_AFTER - 60, "on": True}
        st, _, _ = decide(hb, None, T0)
        st, _, _ = decide(hb, st, T0 + 300, [("c1", "wd:1h"), ("c2", "wd:quiet")])
        st, m, _ = decide(hb, st, T0 + 9000); self.assertEqual(m, [])
    def test_back_up_and_down_again(self):
        st, _, _ = decide({"at": T0 - DOWN_AFTER - 60}, None, T0)
        st, m, _ = decide({"at": T0 + 500}, st, T0 + 600); self.assertFalse(st["down"]); self.assertEqual(m, [])  # NAS sends "back"
        st, m, _ = decide({"at": T0 + 500}, st, T0 + 500 + DOWN_AFTER + 60); self.assertEqual(len(m), 1)
    def test_cap_per_day(self):
        st, total, t, at = None, 0, T0, T0
        for i in range(6):  # flapping: down, up, down, up...
            st, m, _ = decide({"at": at}, st, at + DOWN_AFTER + 60); total += len(m)
            at = at + DOWN_AFTER + 120; st, _, _ = decide({"at": at}, st, at + 60)
        self.assertLessEqual(total, MAX_PER_DAY)
    def test_off_and_quiet(self):
        st, m, _ = decide({"at": T0 - DOWN_AFTER - 60, "on": False}, None, T0); self.assertEqual(m, [])
        st, m, _ = decide({"at": T0 - DOWN_AFTER - 60, "on": True, "quiet": T0 + 3600}, None, T0); self.assertEqual(m, [])

if __name__ == "__main__":
    unittest.main()
