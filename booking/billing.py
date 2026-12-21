"""Single-writer request ledger. All money is integer nanodollars."""
from collections import Counter
from datetime import datetime,timezone
import fcntl
import hashlib
import http.client
import json
import os
from pathlib import Path
import threading
import time
import urllib.error
import urllib.request
from .prompts import compact

LUNA="gpt-6-luna"
NANO="gpt-5.4-nano-2026-03-17"
# uncached, cache read, cache write (30 min), output. USD per million x 1,000.
PRICE={LUNA:(100,10,125,500), NANO:(200,20,200,1250)}
CAP={"pilot":1_500_000_000,"formal":7_500_000_000,"controls":1_000_000_000}
BUDGET=10_000_000_000
def pool(stage):
    return {"probe":"pilot","pilot":"pilot","formal":"formal","ablation":"controls","idempotent":"controls"}[stage]

def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")

def digest(data):
    return hashlib.sha256(data).hexdigest()

def cost(model, n_in, n_out, cached=0, write=0):
    price,hit,store,output=PRICE[model]
    if not 0<=cached+write<=n_in or min(cached,write,n_out)<0:
        raise ValueError("Impossible token counts")
    return (n_in-cached-write)*price + cached*hit + write*store + n_out*output

def read_key():
    # The environment contains the location only. Do not copy configuration into this directory.
    path=Path(os.environ["BOOKING_KEY_FILE"])
    lines=path.read_text(encoding="utf-8").splitlines()
    keys=[line.partition("=")[2].strip().strip('"').strip("'") for line in lines if line.startswith("CHATGPTKEY=")]
    if len(keys)!=1 or not keys[0].startswith("sk-"):
        raise ValueError("Expected one CHATGPTKEY in the external key file")
    return keys[0]

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None

class StopRun(RuntimeError):
    """A run cannot continue within the frozen protocol."""

class Ledger:
    def __init__(self, file):
        self.lock=threading.Lock()
        self.stream=Path(file).open("a+",encoding="utf-8")
        fcntl.flock(self.stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        self.stream.seek(0)
        self.spent=Counter()
        self.reserves={}
        self.responses={}
        self.requests=Counter()
        self.failures=Counter()
        self.seq=0
        self.stopped=False
        for line in self.stream:
            self.apply(json.loads(line))

    def apply(self,item):
        key=item["request_id"]
        group=pool(item["stage"])
        if item["event"]=="reserve":
            self.seq+=1
            self.spent[group]+=item["reserve_nano"]
            self.reserves[key]=item["reserve_nano"]
            self.requests[item["stage"]]+=1
        elif item["event"]=="complete":
            self.spent[group]+=item["paid_nano"]-self.reserves.pop(key)
            if item["stage"]!="probe":
                self.responses[item["slot"]]=item
        elif item["event"]=="error":
            # Unknown billing is conservatively charged at the full reservation.
            self.failures[item["stage"]]+=1
        else:
            raise ValueError(item["event"])

    def append(self,item):
        self.stream.write(compact(item)+"\n")
        self.stream.flush()
        self.apply(item)

    def reserve(self,stage,slot,bodyhash,model,amount):
        group=pool(stage)
        with self.lock:
            if self.stopped or self.spent[group]+amount>CAP[group] or sum(self.spent.values())+amount>BUDGET:
                self.stopped=True
                raise StopRun("Request refused by the local spending cap or a previous stop")
            key=f"r{self.seq+1:06d}"
            self.append(dict(event="reserve",stage=stage,slot=slot,request_id=key,body_sha256=bodyhash,
                             model=model,reserve_nano=amount,time=stamp()))
            return key

    def totals(self):
        with self.lock:
            return dict(requests=dict(self.requests),errors=dict(self.failures),reserved_or_paid_usd=sum(self.spent.values())/1e9,
                        unconfirmed=len(self.reserves),by_pool_usd={k:v/1e9 for k,v in self.spent.items()})

class Client:
    def __init__(self,ledger):
        self.ledger=ledger
        self.key=read_key()
        self.local=threading.local()

    def ask(self,stage,slot,body):
        data=compact(body).encode()
        bodyhash=digest(data)
        model=body["model"]
        existing=self.ledger.responses.get(slot)
        if existing is not None:
            if existing["body_sha256"]!=bodyhash:
                raise StopRun("A shared request changed. Check the frozen configuration.")
            return existing
        # UTF-8 bytes plus protocol overhead exceed the token count of these short requests.
        tokens=len(data)+512
        amount=tokens*max(PRICE[model][:3])+body["max_completion_tokens"]*PRICE[model][-1]
        if not hasattr(self.local,"opener"):
            self.local.opener=urllib.request.build_opener(NoRedirect)
        for attempt in (1,2):
            key=self.ledger.reserve(stage,slot,bodyhash,model,amount)
            req=urllib.request.Request("https://api.openai.com/v1/chat/completions",data=data,
                headers={"Content-Type":"application/json","Authorization":"Bearer "+self.key})
            t=time.perf_counter()
            status=0
            try:
                with self.local.opener.open(req,timeout=60) as response:
                    status=response.status
                    result=json.load(response)
            except (OSError,http.client.HTTPException,urllib.error.URLError,json.JSONDecodeError) as ex:
                status=getattr(ex,"code",status)
                err=dict(kind=type(ex).__name__,http=status)
                if isinstance(ex,urllib.error.HTTPError):
                    try:
                        error=json.loads(ex.read())["error"]
                    except (ValueError,TypeError,KeyError):
                        error={}
                    for k in ("param","type","code"):
                        val=error.get(k)
                        if isinstance(val,str) and len(val)<96 and "sk-" not in val:
                            err[k]=val
                with self.ledger.lock:
                    self.ledger.append(dict(event="error",time=stamp(),stage=stage,slot=slot,request_id=key,
                        seconds=round(time.perf_counter()-t,6),error=err))
                if attempt==1 and (status in (0,408,409,429) or status>=500):
                    time.sleep(3)
                    continue
                raise StopRun("Provider request failed: "+compact(err)) from None
            latency=round(time.perf_counter()-t,6)
            u=result["usage"]
            ip,op=u["prompt_tokens"],u["completion_tokens"]
            cached=u["prompt_tokens_details"]["cached_tokens"]
            write=u["prompt_tokens_details"].get("cache_write_tokens",0)
            paid=cost(model,ip,op,cached,write)
            c=result["choices"][0]
            msg=c["message"]
            action=dict(finish_reason=c["finish_reason"],content=msg.get("content"),
                        calls=[v["function"] for v in (msg.get("tool_calls") or [])])
            item=dict(event="complete",stage=stage,slot=slot,request_id=key,body_sha256=bodyhash,time=stamp(),
                      model=model,returned_model=result["model"],input=ip,output=op,cached=cached,write=write,
                      reasoning=u["completion_tokens_details"]["reasoning_tokens"],paid_nano=paid,
                      seconds=latency,choice=action)
            if self.key in compact(item) or "sk-" in compact(action):
                raise StopRun("Unexpected sensitive string blocked before logging")
            with self.ledger.lock:
                self.ledger.append(item)
            if paid>amount or op>body["max_completion_tokens"] or result["model"]!=model:
                raise StopRun("Unexpected usage or provider model version")
            return item
