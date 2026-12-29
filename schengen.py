"""Schengen short-stay 90/180 rolling counter. Entry/exit days count."""
from datetime import date,timedelta
LIMIT=90; WINDOW=180
def expand(stays):
    days=set()
    for entry,exit_ in stays:
        if exit_<entry: raise ValueError("exit before entry")
        d=entry
        while d<=exit_:
            days.add(d); d+=timedelta(days=1)
    return days
def days_used(stays,on):
    start=on-timedelta(days=WINDOW-1)
    return sum(1 for d in expand(stays) if start<=d<=on)
def remaining(stays,on):
    return max(0,LIMIT-days_used(stays,on))
def can_stay(stays,entry,nights):
    """True if a stay of `nights` days from entry never exceeds 90/180."""
    planned=[(entry,entry+timedelta(days=nights-1))]
    all_days=expand(stays)|expand(planned)
    d=entry
    while d<=entry+timedelta(days=nights-1):
        start=d-timedelta(days=WINDOW-1)
        if sum(1 for x in all_days if start<=x<=d)>LIMIT: return False
        d+=timedelta(days=1)
    return True
def earliest_entry(stays,want_days,not_before):
    d=not_before
    for _ in range(400):
        if can_stay(stays,d,want_days): return d
        d+=timedelta(days=1)
    return None
