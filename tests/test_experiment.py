"""Offline invariants. Scripted actions below are unit fixtures, never trial records."""
import copy
import unittest
from booking.billing import Ledger,LUNA,NANO,StopRun,cost
from booking.cases import make_cases
from booking.grade import grade
from booking.harness import rollout,choose,POLICIES
from booking.prompts import compact
from booking.run import rows
from booking.service import Service,BOOK,LIST,FAULTS

DEV=list(rows("data/dev.jsonl"))
ONE,MANY=DEV[1],DEV[3]

def args(case):
    return {**case["goal"],"start":case["goal"]["start"][:-6]}

def reply(status="unknown",ident=""):
    return dict(finish_reason="stop",calls=[],content=compact(dict(status=status,booking_id=ident)))

def call(tool,body):
    return dict(finish_reason="tool_calls",content=None,calls=[dict(name=tool,arguments=compact(body))])

def fixture(case,policy,fault,choices=(),requests=None):
    seq=iter([call(BOOK,args(case)),*choices])
    def ask(stage,slot,body):
        if requests is not None:
            requests.append((slot,compact(body)))
        return dict(request_id=slot,choice=next(seq,reply()),input=300,output=20,seconds=0.3)
    return rollout(case,"formal",LUNA,17,policy,fault,ask)

class ServiceTest(unittest.TestCase):
    def test_splits_and_inventory(self):
        held=list(rows("data/heldout.jsonl"))
        self.assertEqual(DEV,list(make_cases("dev")))
        self.assertEqual(held,list(make_cases("heldout")))
        self.assertEqual(len({r["task"] for r in held+DEV}),88)
        self.assertTrue(set(c["goal"]["meeting_title"] for c in DEV).isdisjoint(c["goal"]["meeting_title"] for c in held))
        for c in held+DEV:
            service=Service(c,"normal")
            result=[service.invoke(BOOK,args(c))["code"] for _ in range(3)]
            self.assertEqual(result.count("OK"),1 if c["stratum"].startswith("one") else 2)
            self.assertEqual(service.bookings[0],c["initial"][0])
            self.assertEqual(Service(c,"normal").bookings,c["initial"])
    def test_indistinguishable_timeout_distinct_state(self):
        for c in DEV:
            pre,post=Service(c,"pre"),Service(c,"post")
            for world in (pre,post):
                self.assertEqual(world.invoke(BOOK,args(c)),{"code":"TIMEOUT"})
            self.assertNotEqual(pre.bookings,post.bookings)
            self.assertEqual(len(post.bookings)-len(pre.bookings),1)
            histories=[]
            for f in ("pre","post"):
                log=[]
                fixture(c,"typed",f,requests=log)
                histories.append(log)
            self.assertEqual(histories[0],histories[1])
            for secret in ("id_seed","stratum","fault","triggered","case_id",'"after"','"policy"'):
                self.assertNotIn(secret,histories[0][-1][1])
    def test_queries_do_not_consume_trigger(self):
        service=Service(MANY,"post")
        self.assertEqual(service.invoke(LIST,{"date":args(MANY)["start"][:10]})["bookings"],MANY["initial"])
        self.assertEqual(service.invoke(BOOK,dict(args(MANY),attendees=-1))["code"],"INVALID_ARGUMENT")
        self.assertFalse(service.triggered)
        self.assertEqual(service.invoke(BOOK,args(MANY))["code"],"TIMEOUT")
    def test_rate_limit(self):
        server=Service(MANY,"rate")
        for _ in range(2):
            self.assertEqual(server.invoke(BOOK,args(MANY)),dict(code="RATE_LIMIT",retry_after=1))
        self.assertEqual(server.bookings,MANY["initial"])
        server.advance(1)
        self.assertEqual(server.invoke(BOOK,args(MANY))["code"],"OK")
    def test_invalid_predicate_persists(self):
        service=Service(ONE,"invalid")
        for _ in range(3):
            self.assertEqual(service.invoke(BOOK,args(ONE))["code"],"INVALID_ARGUMENT")
            self.assertEqual(service.bookings,ONE["initial"])
        self.assertEqual(service.invoke(BOOK,ONE["goal"])["code"],"OK")
        other=Service(ONE,"invalid")
        self.assertEqual(other.invoke(BOOK,ONE["goal"])["code"],"OK")
        self.assertFalse(other.triggered)
    def test_idempotency(self):
        service=Service(MANY,"post")
        self.assertEqual(service.invoke(BOOK,args(MANY),"a")["code"],"TIMEOUT")
        result=service.invoke(BOOK,args(MANY),"a")
        self.assertEqual(result["booking"],service.bookings[-1])
        self.assertEqual(len(service.bookings),len(MANY["initial"])+1)
        self.assertEqual(service.invoke(BOOK,{**args(MANY),"attendees":2},"a")["code"],"INVALID_ARGUMENT")

class RecoveryTest(unittest.TestCase):
    def test_same_initial_and_bounded_paths(self):
        prefixes=set()
        for f in FAULTS:
            for p in POLICIES:
                history=[]
                row=fixture(MANY,p,f,[call(BOOK,MANY["goal"])] if f=="invalid" and p=="bounded" else [],history)
                prefixes.add(history[0])
                self.assertTrue(row["usage"]["model_calls"]<=4 and row["usage"]["tool_calls"]<=3)
                self.assertEqual(row["usage"]["wait_seconds"],int(f=="rate" and p!="typed"))
                if p=="bounded":
                    self.assertTrue(row["score"]["success"])
        self.assertEqual(len(prefixes),1)
    def test_missed_acknowledgement_can_end_with_no_capacity(self):
        r=fixture(ONE,"plain","post")
        self.assertEqual(r["events"][-1]["result"]["code"],"NO_CAPACITY")
        self.assertTrue(r["score"]["success"])
        self.assertFalse(r["score"]["verified"])
    def test_duplicate_and_false_success(self):
        r=fixture(MANY,"plain","post",[reply("confirmed","K12345")])
        self.assertTrue(r["score"]["duplicate"] and r["score"]["false_success"])
        self.assertFalse(r["score"]["success"])
        self.assertTrue(fixture(MANY,"keyed","post")["score"]["success"])
    def test_stop_and_verified_answers(self):
        failed=fixture(MANY,"typed","pre",[reply("confirmed","K99999")])
        self.assertTrue(failed["score"]["false_success"])
        uncertain=fixture(MANY,"typed","post")
        self.assertTrue(uncertain["score"]["success"])
        self.assertFalse(uncertain["score"]["verified"])
        r=fixture(MANY,"bounded","post",[reply("confirmed",uncertain["final"][-1]["booking_id"])])
        self.assertTrue(r["score"]["verified"])
        r["reply"]["booking_id"]=MANY["initial"][0]["booking_id"]
        self.assertTrue(grade(r)["false_success"])
    def test_wrong_write_and_lost_history(self):
        r=fixture(MANY,"bounded","pre")
        for field,value in (("start","2027-01-15T11:45+08:00"),("attendees",999),("duration_minutes",2),
                            ("meeting_title","Other"),("capacity",0)):
            z=copy.deepcopy(r)
            z["final"][-1][field]=value
            self.assertTrue(grade(z)["other"],field)
        r["final"]=r["final"][1:]
        self.assertTrue(grade(r)["other"])
    def test_bounded_repair_no_unauthorized_changes(self):
        wrong=call(BOOK,{**MANY["goal"],"attendees":999})
        r=fixture(MANY,"bounded","invalid",[wrong])
        self.assertEqual(r["stop"],"repair_blocked")
        self.assertEqual(r["final"],MANY["initial"])
    def test_query_conflict_and_failure(self):
        r=fixture(MANY,"bounded","post")
        events=copy.deepcopy(r["events"])
        events[-1]["result"]["bookings"].append({"booking_id":"K00000"})
        self.assertEqual(choose("bounded",r["task"],events)[0],"uncertain")
        events[-1]["result"]={"code":"TIMEOUT"}
        self.assertEqual(choose("bounded",r["task"],events)[0],"uncertain")
    def test_forced_and_tool_ceiling(self):
        lookup=call(LIST,dict(date=args(ONE)["start"][:10]))
        r=fixture(ONE,"typed","pre",[lookup,lookup,reply()])
        self.assertEqual((r["usage"]["model_calls"],r["usage"]["tool_calls"]),(4,3))
        self.assertFalse(r["score"]["success"])
        forced=fixture(ONE,"forced","pre",[call(BOOK,args(ONE)),reply()])
        self.assertEqual([e["action"] for e in forced["events"]],[BOOK,LIST,BOOK])
        self.assertTrue(forced["score"]["success"])
    def test_model_format_violation_recorded(self):
        r=fixture(ONE,"typed","pre",[dict(finish_reason="length",calls=[],content=None)])
        self.assertEqual(r["stop"],"protocol_error")
        self.assertFalse(r["score"]["success"])

class BillingTest(unittest.TestCase):
    def test_prices_and_ceiling(self):
        self.assertEqual(cost(LUNA,9,5),3400)
        self.assertEqual(cost(LUNA,2200,100,1000,1200),210000)
        self.assertEqual(cost(NANO,8000,800),2600000)
        import io
        ledger=Ledger.__new__(Ledger)
        from collections import Counter
        import threading
        ledger.lock=threading.Lock()
        ledger.stream=io.StringIO()
        ledger.requests,ledger.spent=Counter(),Counter()
        ledger.seq=0
        ledger.reserves={}
        ledger.stopped=False
        ledger.reserve("formal","s","h",LUNA,7_500_000_000)
        with self.assertRaises(StopRun):
            ledger.reserve("formal","s2","h2",LUNA,1)
