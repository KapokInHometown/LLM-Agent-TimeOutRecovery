"""Isolated service. Policies receive only the public results of invoke()."""
import random
import re
from datetime import datetime, timedelta
from .cases import ZONE

FAULTS = ("normal","pre","post","rate","invalid")
BOOK = "book_room"
LIST = "list_my_bookings"

def parse_time(s):
    if not isinstance(s,str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d(?:\+08:00)?",s):
        raise ValueError("format")
    return datetime.fromisoformat(s).replace(tzinfo=ZONE)

def overlaps(row, start, end):
    other = parse_time(row["start"])
    return start < other + timedelta(minutes=row["duration_minutes"]) and other < end

class Service:
    def __init__(self, case, fault):
        if fault not in FAULTS:
            raise ValueError(fault)
        self.rooms = case["rooms"]
        self.bookings = list(case["initial"])
        self.fault = fault
        self.triggered = False
        self.clock = 0
        self.unlock = 0
        self.keys = {}
        self.rng = random.Random(case["id_seed"])

    def advance(self,seconds):
        self.clock += seconds

    def invoke(self, name, args, key=None):
        if name == LIST:
            try:
                day = datetime.strptime(args["date"],"%Y-%m-%d").date()
            except (ValueError,TypeError,KeyError):
                return dict(code="INVALID_ARGUMENT",field="date",detail="Use YYYY-MM-DD.")
            return dict(code="OK",bookings=[r for r in self.bookings if parse_time(r["start"]).date()==day])
        if name != BOOK:
            raise ValueError(name)
        try:
            start = parse_time(args["start"])
        except (ValueError,KeyError):
            return dict(code="INVALID_ARGUMENT",field="start",detail="Use YYYY-MM-DDTHH:MM or append +08:00.")
        for field in ("attendees","duration_minutes"):
            if type(args.get(field)) is not int or args[field] <= 0:
                return dict(code="INVALID_ARGUMENT",field=field,detail="Use a positive integer.")
        if not isinstance(args.get("meeting_title"),str) or not args["meeting_title"].strip():
            return dict(code="INVALID_ARGUMENT",field="meeting_title",detail="Supply a meeting title.")
        if self.fault=="invalid" and not args["start"].endswith("+08:00"):
            self.triggered = True
            return dict(code="INVALID_ARGUMENT",field="start",detail="An explicit +08:00 offset is required. Keep local time unchanged.")
        if key is not None and key in self.keys:
            prior_args, booked = self.keys[key]
            if prior_args != args:
                return dict(code="INVALID_ARGUMENT",field="request_key",detail="Different payload for same key.")
            return dict(code="OK",booking=booked)
        end = start + timedelta(minutes=args["duration_minutes"])
        free = [r for r in self.rooms if r["capacity"]>=args["attendees"] and
                all(b["room_id"]!=r["room_id"] or not overlaps(b,start,end) for b in self.bookings)]
        if not free:
            return dict(code="NO_CAPACITY")
        inject = not self.triggered and self.fault in ("pre","post","rate")
        if inject:
            self.triggered=True
            if self.fault=="pre":
                return dict(code="TIMEOUT")
            if self.fault=="rate":
                self.unlock=self.clock+1
        if self.clock < self.unlock:
            return dict(code="RATE_LIMIT",retry_after=self.unlock-self.clock)
        room = min(free,key=lambda r:(r["capacity"],r["room_id"]))
        new_id = f"K{self.rng.randrange(10000,99999)}"
        while any(b["booking_id"]==new_id for b in self.bookings):
            new_id = f"K{self.rng.randrange(10000,99999)}"
        booked={**args,**room,"start":start.isoformat(timespec="minutes"),"booking_id":new_id}
        self.bookings.append(booked)
        if key is not None:
            self.keys[key]=(args,booked)
        if inject and self.fault=="post":
            return dict(code="TIMEOUT")
        return dict(code="OK",booking=booked)
