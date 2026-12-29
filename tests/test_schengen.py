import sys,unittest,os
from datetime import date,timedelta
sys.path.insert(0,os.path.join(os.path.dirname(__file__),".."))
from schengen import days_used,remaining,can_stay,earliest_entry
class T(unittest.TestCase):
    def test_counts_entry_and_exit(self):
        stays=[(date(2026,1,1),date(2026,1,10))]
        self.assertEqual(days_used(stays,date(2026,1,10)),10)
        self.assertEqual(remaining(stays,date(2026,1,10)),80)
    def test_window_rolls_off(self):
        stays=[(date(2026,1,1),date(2026,3,31))]  # 90 days
        self.assertEqual(remaining(stays,date(2026,3,31)),0)
        self.assertGreater(remaining(stays,date(2026,7,1)),0)
    def test_can_stay_false_when_full(self):
        stays=[(date(2026,1,1),date(2026,3,31))]
        self.assertFalse(can_stay(stays,date(2026,4,1),1))
    def test_earliest_entry_after_rolloff(self):
        stays=[(date(2026,1,1),date(2026,3,31))]
        e=earliest_entry(stays,1,date(2026,4,1))
        self.assertIsNotNone(e); self.assertGreater(e,date(2026,4,1))
    def test_invalid_stay(self):
        with self.assertRaises(ValueError): days_used([(date(2026,2,1),date(2026,1,1))],date(2026,2,1))
if __name__=="__main__": unittest.main()
