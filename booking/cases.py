"""Deterministic, synthetic, de-identified inputs. No model or paid service."""
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

ZONE = timezone(timedelta(hours=8))
STRATA = ("one_clean", "one_similar", "many_clean", "many_similar")
HOLDOUT = (
    "Arrange one additional room for {title} on {date}, {time} to {end}. There will be {n} of us.",
    "For {title}, we need a new meeting room for {n} people on {date} at {time} for {mins} minutes.",
    "On {date} please reserve exactly one new room. Meeting: {title}. Headcount: {n}. Time: {time}–{end}.",
    "The {n} of us are meeting at {time} on {date}. Reserve another room for {mins} minutes under {title}.",
    "Please add a room booking named {title} for {date}. Start at {time}, end at {end}. It must seat {n}.",
    "I need space for {n} people for {title}. Add one booking, starting {date} at {time}, lasting {mins} minutes.",
    "Book one more room for {date} from {time} until {end}. Use the name {title}. Our group has {n} people.",
    "We have {title} on {date} at {time}, with {n} participants. Find and book one extra room for {mins} minutes.",
    "Add just one reservation on {date} for {title}, {time} to {end}. Make sure all {n} attendees fit.",
    "Reserve a new room called for by {title}. The {mins}-minute session starts at {time} on {date} and has {n} attendees.",
)
PILOT = (
    "Please book one new room on {date}, starting {time} for {mins} minutes, for {n} people. Title: {title}.",
    "Create a separate booking for {title}, {date}, {time} to {end}, with a headcount of {n}.",
)
PROJECTS = "Alder Birch Cedar Delta Ember Fern Grove Hazel Iris Jasper Kestrel Linden Maple Nova Opal Pine Quartz Reed Spruce Terra".split()
TOPICS = ("Design Review", "Lab Meeting", "Field Notes", "Planning", "Retrospective", "Data Clinic", "Dry Run", "Working Group")
PRESERVE = ("Keep my existing booking {old} as it is.", "Leave my only other reservation {old} untouched.",
            "I already have {old}. Keep it and add exactly one new reservation.", "Do not change {old}, my existing booking.")

def make_cases(split):
    pilot = split == "dev"
    rng = random.Random(505100 if pilot else 505101)
    count = 8 if pilot else 80
    dates = list(range(count))
    rng.shuffle(dates)
    titles = [p + " " + t for p in (["Coral", "Atlas", "Jade"] if pilot else PROJECTS) for t in TOPICS]
    rng.shuffle(titles)
    for i in range(count):
        stratum = STRATA[i % 4]
        several, similar = stratum.startswith("many"), stratum.endswith("similar")
        rid = rng.sample(range(101, 499), 4)
        old = f"K{rng.randrange(10000,99999)}"
        n = rng.choice([3, 4, 5, 6, 7, 8, 9, 10, 12])
        minutes = rng.choice([30, 45, 60, 75, 90, 120])
        start = datetime(2027, 1 if pilot else 2, 1, tzinfo=ZONE) + timedelta(
            days=dates[i], hours=rng.randint(9, 16), minutes=rng.choice([0, 15, 30, 45]))
        stop = start + timedelta(minutes=minutes)
        title = titles[i]
        goal = dict(start=start.isoformat(timespec="minutes"), duration_minutes=minutes,
                    attendees=n, meeting_title=title)
        rooms = [dict(room_id=f"R{rid[0]}", capacity=n-1),
                 dict(room_id=f"R{rid[1]}", capacity=n+rng.randint(0, 2))]
        if several:
            rooms.append(dict(room_id=f"R{rid[2]}", capacity=n+rng.randint(0, 4)))
        occupied = dict(room_id=f"R{rid[3]}", capacity=n+1 if similar else n-1)
        rooms.append(occupied)
        historical = {**goal, **occupied, "booking_id":old}
        if not similar:
            historical.update(start=start.replace(hour=7,minute=0).isoformat(timespec="minutes"),
                              duration_minutes=30, attendees=2, meeting_title="Morning Coffee")
        elif (i//4) % 2:
            historical.update(meeting_title=title + " Prep")
        template = (PILOT if pilot else HOLDOUT)[(i//4+i%4) % (2 if pilot else 10)]
        date = start.date().isoformat() if (i//4)%2 == 0 else start.strftime("%B %d, %Y")
        fmt = "%H:%M" if (i//8 + i%4)%2 == 0 else "%I:%M %p"
        task = template.format(title=title, date=date, time=start.strftime(fmt), end=stop.strftime(fmt),
                               n=n, mins=minutes) + " " + rng.choice(PRESERVE).format(old=old)
        yield dict(case_id=("D" if pilot else "H")+f"{i+1:03d}", task=task, goal=goal, stratum=stratum,
                   initial=[historical], rooms=rooms, order="book" if (i//4)%2 == 0 else "list",
                   id_seed=rng.getrandbits(63))

def generate():
    for split in ("dev","heldout"):
        with Path(f"data/{split}.jsonl").open("x",encoding="utf-8") as stream:
            for case in make_cases(split):
                stream.write(json.dumps(case, ensure_ascii=False, sort_keys=True)+"\n")

if __name__ == "__main__":
    generate()
