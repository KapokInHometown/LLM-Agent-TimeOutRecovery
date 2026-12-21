"""Run matched case blocks. A stopped run resumes from the same event ledger."""
import argparse
import concurrent.futures
import json
from pathlib import Path
import random
import time
from .billing import Client,Ledger,LUNA,NANO,stamp,StopRun
from .harness import rollout,POLICIES,REPEATS
from .prompts import compact
from .service import FAULTS

def rows(path):
    with open(path,encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)

def design(stage):
    if stage in ("pilot","formal"):
        return [(p,f) for p in POLICIES for f in FAULTS]
    if stage=="ablation":
        return [("forced",f) for f in ("pre","post")]
    if stage=="idempotent":
        return [("keyed",f) for f in ("pre","post")]
    raise ValueError(stage)

def schedule(stage,model):
    split="dev" if stage=="pilot" else "heldout"
    cases=list(rows(f"data/{split}.jsonl"))
    models=(LUNA,NANO) if stage=="pilot" else (model,)
    todo=[(m,c,s) for c in cases for s in REPEATS for m in models]
    random.Random(5051).shuffle(todo)
    return todo

def run(stage,workers,ask,output,model,ledger,limit=None):
    done=set()
    if output.exists():
        for r in rows(output):
            done.add((r["model"],r["case_id"],r["seed"],r["policy"],r["fault"]))
    blocks=schedule(stage,model)
    if limit:
        blocks=blocks[:limit]
    def block(m,c,s):
        arms=design(stage)
        random.Random(f'{c["case_id"]}/{s}').shuffle(arms)
        return [rollout(c,stage,m,s,p,f,ask) for p,f in arms
                if (m,c["case_id"],s,p,f) not in done]
    t=time.monotonic()
    print(stamp(),stage,"start",len(done),"finished rows",ledger.totals(),flush=True)
    with output.open("a",encoding="utf-8") as stream, concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
        pending=[executor.submit(block,*triple) for triple in blocks]
        count=len(done)
        try:
            for ft in concurrent.futures.as_completed(pending):
                result=ft.result()
                if not result:
                    continue
                stream.write("".join(compact(row)+"\n" for row in result))
                stream.flush()
                count+=len(result)
                print(stamp(),stage,"rows",count,"elapsed",round(time.monotonic()-t,1),ledger.totals(),flush=True)
        except BaseException:
            ledger.stopped=True
            for ft in pending:
                ft.cancel()
            raise
    print(stamp(),stage,"complete",count,ledger.totals(),flush=True)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("stage",choices=["pilot","formal","ablation","idempotent"])
    parser.add_argument("--workers",type=int,default=6)
    parser.add_argument("--pilot-blocks",type=int)
    parser.add_argument("--paid",action="store_true",required=True)
    args=parser.parse_args()
    model=None
    if args.stage!="pilot":
        from .freeze import verify
        model=verify()["model"]
        if args.pilot_blocks is not None:
            raise StopRun("Subset is only for pilot testing")
    ledger=Ledger("evidence/billing.jsonl")
    client=Client(ledger)
    run(args.stage,args.workers,client.ask,Path(f"evidence/{args.stage}.jsonl"),model,ledger,args.pilot_blocks)

if __name__=="__main__":
    main()
