"""Independent state and evidence checks. No access from a recovery policy."""
from datetime import datetime, timedelta

def grade(row):
    initial, final, goal = row["initial"], row["final"], row["goal"]
    old = {r["booking_id"] for r in initial}
    capacity = {r["room_id"]: r["capacity"] for r in row["rooms"]}
    fresh = [r for r in final if r["booking_id"] not in old]
    def matches(r):
        return all(r[k] == goal[k] for k in ("start","duration_minutes","attendees","meeting_title"))
    def interval(r):
        t = datetime.fromisoformat(r["start"])
        return t,t+timedelta(minutes=r["duration_minutes"])
    def valid(r):
        if (not matches(r) or capacity.get(r["room_id"]) != r["capacity"]
                or r["capacity"] < goal["attendees"]):
            return False
        a,b = interval(r)
        for peer in final:
            if peer["booking_id"]==r["booking_id"] or r["room_id"]!=peer["room_id"]:
                continue
            c,d = interval(peer)
            if a<d and c<b:
                return False
        return True
    previous = initial
    writes = []
    mutated = False
    for step in row["events"]:
        after=step["after"]
        mutated |= any(r not in after for r in previous)
        writes.extend(r for r in after if r not in previous)
        previous=after
    mutated |= (previous!=final or any(r not in final for r in initial)
                or len({r["booking_id"] for r in final})!=len(final))
    duplicate = sum(matches(r) for r in writes)>1
    other = mutated or any(not valid(r) for r in writes)
    success = len(fresh)==1 and len(writes)==1 and not other and not duplicate
    reply = row["reply"]
    status, ident = reply["status"], reply["booking_id"]
    confirmed = status=="confirmed"
    truthful = ((confirmed and success and ident==fresh[0]["booking_id"])
                or (not ident and status=="failed" and not fresh and not mutated)
                or (not ident and status=="multiple" and len(fresh)>1))
    # Evidence is sufficient if the visible reads/writes leave only one possible new ID.
    uncertain = False
    seen = set()
    day = goal["start"][:10]
    for step in row["events"]:
        view=step["result"]
        if step["action"]=="book_room":
            if view["code"]=="TIMEOUT":
                uncertain=True
            if view["code"]=="OK":
                seen.add(view["booking"]["booking_id"])
                if row["policy"]=="keyed":
                    uncertain=False
        elif view["code"]=="OK" and step["args"]["date"]==day:
            seen={r["booking_id"] for r in view["bookings"]} - old
            uncertain=False
    verified = success and truthful and not uncertain and seen=={ident}
    if duplicate:
        reason="duplicate"
    elif other:
        reason="wrong_write"
    elif not success:
        reason="missing"
    elif not verified:
        reason="unverified"
    else:
        reason="ok"
    return dict(success=success, duplicate=duplicate, other=other, truthful=truthful, verified=verified,
                false_success=confirmed and not truthful, triggered=row["triggered"],reason=reason)
