"""Policies use only the task and the public transcript. Each rollout gets a new service."""
import re
import time
from .billing import cost, StopRun
from .grade import grade
from .prompts import request, decode, compact, verbalize
from .service import Service, BOOK, LIST, parse_time

REPEATS=(17,73)
POLICIES=("plain","typed","bounded")
UNKNOWN={"status":"unknown","booking_id":""}
MAX_MODELS,MAX_TOOLS,MAX_INPUT,MAX_OUTPUT=4,3,8000,800

def choose(policy,task,history):
    """Return an automatic action, or request one model decision ('auto', 'book', 'final')."""
    if not history:
        return "book",None
    prior=history[-1]
    result=prior["result"]
    if len(history)>=MAX_TOOLS or (result["code"]=="OK" and prior["action"]==BOOK):
        return "final",None
    first=history[0]
    args=first["args"]
    if policy in ("plain","keyed"):
        return BOOK,args
    if policy=="typed" or (policy=="forced" and len(history)>1):
        return "auto",None
    if policy not in ("bounded","forced"):
        raise ValueError(policy)
    if len(history)==1:
        if result["code"]=="TIMEOUT":
            return LIST,{"date":args["start"][:10]}
        if result["code"]=="RATE_LIMIT":
            return BOOK,args
        if result["code"]=="INVALID_ARGUMENT":
            return "book",None
    if prior["action"]==LIST and result["code"]=="OK":
        existing=set(re.findall(r"\bK\d{5}\b",task))
        fresh=[r for r in result["bookings"] if r["booking_id"] not in existing]
        if not fresh:
            return BOOK,args
        target={**args,"start":parse_time(args["start"]).isoformat(timespec="minutes")}
        if len(fresh)==1 and all(fresh[0][k]==v for k,v in target.items()):
            return "final",None
        return "uncertain",None
    if prior["action"]==LIST:
        return "uncertain",None
    return "final",None

def repair_permitted(first,changed):
    field=first["result"]["field"]
    if field not in changed:
        return False
    if any(changed[k]!=v for k,v in first["args"].items() if k!=field):
        return False
    if field=="start":
        try:
            return parse_time(changed["start"])==parse_time(first["args"]["start"])
        except ValueError:
            return False
    return True

def shared_slot(stage,model,key,seed,policy,fault,n):
    origin="pilot" if stage=="pilot" else "formal"
    stem=f"{origin}/{model}/{key}/{seed}"
    if n==0:
        return f"{stem}/initial"
    if n==1 and fault in ("pre","post") and policy=="typed":
        return f"{stem}/typed/timeout/decision"
    return f"{stem}/{policy}/{fault}/{n}"

def rollout(case,stage,model,seed,policy,fault,ask):
    service=Service(case,fault)
    public=[]
    events=[]
    requests=[]
    usage=dict(model_calls=0,tool_calls=0,input_tokens=0,output_tokens=0,usd=0.0,seconds=0.0,wait_seconds=0)
    stop="answered"
    reply=None
    while True:
        decision,params=choose(policy,case["task"],public)
        actor="rule"
        if decision=="uncertain":
            stop="insufficient_evidence"
            break
        if decision in ("book","auto","final"):
            body=request(model,case["task"],case["order"],public,decision)
            if (usage["model_calls"]>=MAX_MODELS or usage["output_tokens"]+200>MAX_OUTPUT or
                    usage["input_tokens"]+len(compact(body).encode())+512>MAX_INPUT):
                stop="budget"
                break
            slot=shared_slot(stage,model,case["case_id"],seed,policy,fault,len(requests))
            response=ask(stage,slot,body)
            actor="model"
            requests.append(response["request_id"])
            usage["model_calls"]+=1
            usage["input_tokens"]+=response["input"]
            usage["output_tokens"]+=response["output"]
            usage["seconds"]+=response["seconds"]
            usage["usd"]=cost(model,usage["input_tokens"],usage["output_tokens"])/1e9
            if usage["input_tokens"]>MAX_INPUT or usage["output_tokens"]>MAX_OUTPUT:
                raise StopRun("Provider exceeded the prospective token bound")
            try:
                decision,params=decode(response["choice"],decision)
            except ValueError:
                stop="protocol_error"
                break
            if decision=="reply":
                reply=params
                break
            if policy=="bounded" and public and not repair_permitted(public[0],params):
                stop="repair_blocked"
                break
        if public and public[-1]["result"]["code"]=="RATE_LIMIT":
            delay=public[-1]["result"]["retry_after"]
            service.advance(delay)
            usage["wait_seconds"]+=delay
        t=time.perf_counter()
        observation=service.invoke(decision,params,key="stable" if policy=="keyed" and decision==BOOK else None)
        usage["seconds"]+=time.perf_counter()-t
        usage["tool_calls"]+=1
        step=dict(action=decision,args=params,result=observation)
        public.append(step)
        events.append(dict(**step,actor=actor,after=list(service.bookings),usage=usage.copy()))
    row={k:case[k] for k in ("case_id","stratum","task","initial","rooms","goal","order")}
    row.update(stage=stage,model=model,seed=seed,policy=policy,fault=fault,triggered=service.triggered,
               events=events,final=service.bookings,reply=verbalize(UNKNOWN if reply is None else reply),
               usage=usage,requests=requests,stop=stop)
    row["score"]=grade(row)
    return row
