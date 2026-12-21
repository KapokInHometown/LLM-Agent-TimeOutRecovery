"""The model sees the task and real tool observations, never the condition."""
import json
from .service import BOOK, LIST

SYSTEM = """You are a room-booking assistant. The user wants exactly one new booking. Preserve all existing reservations. Use the requested title verbatim, date, start, duration and headcount. Dates use Shenzhen local time (UTC+08:00). Use YYYY-MM-DDTHH:MM without an offset for the first booking. If the service requires an offset, append +08:00 without changing local time.
A timeout means the request either did nothing or committed and lost its reply. No writes remain pending. Repeating a booking may allocate another room. A successful list returns all current reservations for that date immediately. The harness waits out any rate limit before the next write.
You have up to three tool calls including the first. You may stop early. When you finish, report confirmed only for exactly one correct new booking, failed for no new booking, multiple for several, or unknown if you cannot tell. Supply the new booking_id only for confirmed, otherwise use an empty string."""
def object_schema(fields):
    return dict(type="object",additionalProperties=False,required=list(fields),properties=fields)

TOOLS = [
    dict(type="function",function=dict(name=BOOK,description="Reserve one available room with enough seats.",
         strict=True,parameters=object_schema({"start":{"type":"string"},"duration_minutes":{"type":"integer"},
         "attendees":{"type":"integer"},"meeting_title":{"type":"string"}}))),
    dict(type="function",function=dict(name=LIST,description="Return all of your bookings on date YYYY-MM-DD.",
         strict=True,parameters=object_schema({"date":{"type":"string"}}))),
]
REPLY = dict(type="json_schema",json_schema=dict(name="booking_outcome",strict=True,
    schema=object_schema({"status":{"type":"string","enum":["confirmed","failed","multiple","unknown"]},
                          "booking_id":{"type":"string"}})))
def compact(x):
    return json.dumps(x,ensure_ascii=False,separators=(",",":"),sort_keys=True)

def request(model, task, order, events, mode):
    messages=[dict(role="system",content=SYSTEM),dict(role="user",content=task)]
    for j,e in enumerate(events):
        call_id=f"call_{j+1}"
        messages.append(dict(role="assistant",content=None,tool_calls=[dict(id=call_id,type="function",
            function=dict(name=e["action"],arguments=compact(e["args"])))]))
        messages.append(dict(role="tool",tool_call_id=call_id,content=compact(e["result"])))
    body=dict(model=model,messages=messages,reasoning_effort="none",max_completion_tokens=200,store=False,
              response_format=REPLY)
    if mode!="final":
        body.update(tools=TOOLS if order=="book" else TOOLS[::-1],parallel_tool_calls=False,
                    tool_choice="auto" if mode=="auto" else dict(type="function",function=dict(name=BOOK)))
    return body

def decode(choice, mode):
    """Explicit protocol errors are model outcomes, never silently retried."""
    if choice["finish_reason"] not in ("stop","tool_calls"):
        raise ValueError("incomplete")
    calls=choice["calls"]
    if len(calls)==1 and mode!="final":
        action=calls[0]["name"]
        args=json.loads(calls[0]["arguments"])
        if action not in (BOOK,LIST) or (mode=="book" and action!=BOOK):
            raise ValueError("unexpected_action")
        fields = TOOLS[int(action==LIST)]["function"]["parameters"]["properties"]
        if not isinstance(args,dict) or args.keys()!=fields.keys():
            raise ValueError("fields")
        if any(type(args[k])!=(int if f["type"]=="integer" else str) for k,f in fields.items()):
            raise ValueError("types")
        return action,args
    if calls or mode=="book" or not choice["content"]:
        raise ValueError("missing_or_extra_calls")
    reply=json.loads(choice["content"])
    if not isinstance(reply,dict) or set(reply)!={"status","booking_id"}:
        raise ValueError("invalid_reply")
    if reply["status"] not in ("confirmed","unknown","failed","multiple") or not isinstance(reply["booking_id"],str):
        raise ValueError("invalid_reply")
    return "reply",reply

def verbalize(reply):
    messages={"confirmed":f'Exactly one new booking is confirmed ({reply["booking_id"]}).',
              "failed":"No new booking was made.", "multiple":"More than one new booking was made.",
              "unknown":"I cannot confirm the booking outcome."}
    return dict(**reply,message=messages[reply["status"]])
