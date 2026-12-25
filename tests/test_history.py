
import unittest,sys; sys.path.insert(0,"tools")
from history import Session, sorted_history, save_answer
class T(unittest.TestCase):
 def test_newest_first(self):
  rows=[Session("a","2026-01-05",80),Session("a","2026-03-01",90),Session("a","2026-02-01",70)]
  self.assertEqual([r.session_date for r in sorted_history(rows)],["2026-03-01","2026-02-01","2026-01-05"])
 def test_answer_needs_question_id(self):
  with self.assertRaises(ValueError): save_answer([],None,"42")
  store=[]; save_answer(store,"q1","42"); self.assertEqual(len(store),1)
if __name__=="__main__": unittest.main()
