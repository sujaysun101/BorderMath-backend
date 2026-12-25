
"""Practice history ordering and answer validation."""
from dataclasses import dataclass
@dataclass
class Session: student:str; session_date:str; score:float
def sorted_history(sessions):
    return sorted(sessions, key=lambda s: s.session_date, reverse=True)
def save_answer(store, question_id, answer):
    if question_id is None or str(question_id).strip()=="": raise ValueError("question id is required")
    store.append({"question_id":question_id,"answer":answer}); return store[-1]
