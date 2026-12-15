import os, json, sqlite3, threading, re
from datetime import datetime, timezone
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

app = FastAPI(title="Zolly Office Assistant — Simulation")
DB = Path(os.getenv("ZOLLY_DB_PATH", "/tmp/zolly_office_demo.sqlite3"))
guard = threading.RLock()
CATEGORIES = ["HVAC", "Plumbing", "Electrical", "Cleaning", "General"]
STAGES = ["new", "awaiting_business", "offered", "confirmed", "in_progress", "completed", "cancelled", "declined", "unresponsive"]
def clock(): return datetime.now(timezone.utc).isoformat(timespec="seconds")
def conn():
    c=sqlite3.connect(DB)
    c.row_factory=sqlite3.Row
    return c
def init():
    DB.parent.mkdir(parents=True,exist_ok=True)
    with guard,conn() as c:
        c.executescript("""CREATE TABLE IF NOT EXISTS requests(
          id INTEGER PRIMARY KEY AUTOINCREMENT, customer TEXT NOT NULL, phone TEXT NOT NULL,
          zip TEXT NOT NULL, issue TEXT NOT NULL, category TEXT NOT NULL, urgency TEXT NOT NULL,
          preferred TEXT, proposed TEXT, status TEXT NOT NULL, owner_note TEXT DEFAULT '',
          created TEXT NOT NULL, updated TEXT NOT NULL, followups INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS events(
          id INTEGER PRIMARY KEY AUTOINCREMENT, request_id INTEGER NOT NULL, actor TEXT NOT NULL,
          event TEXT NOT NULL, details TEXT NOT NULL, created TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS outbox(
          id INTEGER PRIMARY KEY AUTOINCREMENT, request_id INTEGER NOT NULL,
          recipient TEXT NOT NULL, channel TEXT NOT NULL, message TEXT NOT NULL, created TEXT NOT NULL
        );""")
init()
def query(sql,params=()):
    with guard,conn() as c: return [dict(x) for x in c.execute(sql,params)]
def write(sql,params=()):
    with guard,conn() as c:
        cur=c.execute(sql,params);c.commit();return cur.lastrowid
def get_req(rid):
    r=query("SELECT * FROM requests WHERE id=?",(rid,))
    if not r: raise HTTPException(404,"Request not found")
    return r[0]
def log(rid,actor,event,details=""):
    write("INSERT INTO events(request_id,actor,event,details,created) VALUES(?,?,?,?,?)",(rid,actor,event,details,clock()))
def queue(rid,recipient,msg):
    # Demo-only outbox: no external SMS or email is delivered.
    write("INSERT INTO outbox(request_id,recipient,channel,message,created) VALUES(?,?,?,?,?)",(rid,recipient,"SIMULATED SMS",msg,clock()))
def classify(issue):
    t=issue.lower()
    if any(x in t for x in ("air condition","a/c","ac ","cooling","furnace","thermostat","heat pump")): return "HVAC"
    if any(x in t for x in ("leak","pipe","toilet","faucet","drain","plumb")): return "Plumbing"
    if any(x in t for x in ("outlet","electric","breaker","wiring","power")): return "Electrical"
    if any(x in t for x in ("clean","maid","dust")): return "Cleaning"
    return "General"
def urgency_for(text,requested):
    # No autonomous emergency diagnosis. Route possible hazards to human.
    if any(x in text.lower() for x in ("gas smell","smell gas","sparks","electrocution","smoke","fire","carbon monoxide")): return "human_review"
    return requested
def transition(rid,new_status,actor,event,details="",extra=None):
    r=get_req(rid)
    params=[new_status,clock()]
    update="status=?,updated=?"
    for k,v in (extra or {}).items():
        if k not in ("proposed","preferred","owner_note","followups"):raise HTTPException(400,"Invalid field")
        update+=","+k+"=?";params.append(v)
    params.append(rid)
    write("UPDATE requests SET "+update+" WHERE id=?",tuple(params))
    log(rid,actor,event,details)
    return get_req(rid)
class NewRequest(BaseModel):
    customer:str=Field(min_length=2,max_length=80)
    phone:str=Field(min_length=4,max_length=25)
    zip:str=Field(pattern=r"^\d{5}$")
    issue:str=Field(min_length=10,max_length=800)
    preferred:str=Field(default="",max_length=100)
    urgency:str=Field(default="routine",pattern="^(routine|soon|urgent)$")
class Step(BaseModel):
    action:str
    proposed:str=Field(default="",max_length=100)
    note:str=Field(default="",max_length=500)
@app.get("/")
def home():return FileResponse(Path(__file__).parent/"office.html")
@app.get("/office.css")
def css():return FileResponse(Path(__file__).parent/"office.css",media_type="text/css")
@app.get("/office.js")
def js():return FileResponse(Path(__file__).parent/"office.js",media_type="application/javascript")
@app.get("/api/health")
def health():return {"ok":True,"demo":True,"sms_delivery":False,"real_ai":bool(os.getenv("ZOLLY_AI_CONFIGURED"))}
@app.get("/api/office")
def dashboard():
    rs=query("SELECT * FROM requests ORDER BY id DESC")
    ev=query("SELECT * FROM events ORDER BY id DESC")
    out=query("SELECT * FROM outbox ORDER BY id DESC")
    for r in rs:
        r["events"]=[x for x in ev if x["request_id"]==r["id"]]
        r["outbox"]=[x for x in out if x["request_id"]==r["id"]]
    return {"demo":True,"requests":rs,"states":STAGES,"notifications_sent":0,"notice":"Shared fictional test sandbox; SMS and AI language model not connected. All actions are simulated."}
@app.post("/api/requests")
def create(body:NewRequest):
    category=classify(body.issue)
    urgency=urgency_for(body.issue,body.urgency)
    rid=write("INSERT INTO requests(customer,phone,zip,issue,category,urgency,preferred,status,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?)",
       (body.customer,body.phone,body.zip,body.issue,category,urgency,body.preferred,"awaiting_business",clock(),clock()))
    log(rid,"Zolly","request_triaged","Service: "+category+"; urgency: "+urgency+"; rule-based demo triage.")
    queue(rid,"Business","New "+category+" inquiry from "+body.customer+". Review the request and respond.")
    if urgency=="human_review":
        log(rid,"Zolly","human_review_required","Potential safety-sensitive keywords; no automatic booking.")
    else:
        queue(rid,"Customer","We received your request. The business will review it and respond with an available time.")
    return get_req(rid)
@app.post("/api/requests/{rid}/action")
def action(rid:int,b:Step):
    r=get_req(rid)
    a=b.action;s=r["status"]
    if a=="offer" and s in ("awaiting_business","offered") and r["urgency"]!="human_review":
        if len(b.proposed.strip())<5:raise HTTPException(400,"Enter a proposed appointment")
        res=transition(rid,"offered","Business","appointment_offered",b.proposed,{"proposed":b.proposed})
        queue(rid,"Customer","Appointment proposed: "+b.proposed+". Please confirm or request another time.")
    elif a=="accept" and s=="offered":
        res=transition(rid,"confirmed","Customer","appointment_accepted",r["proposed"])
        queue(rid,"Business","Customer confirmed the appointment: "+str(r["proposed"]))
    elif a=="reschedule" and s in ("offered","confirmed") :
        if len(b.proposed.strip())<5:raise HTTPException(400,"Enter the requested time")
        res=transition(rid,"awaiting_business","Customer","reschedule_requested",b.proposed,{"preferred":b.proposed,"proposed":""})
        queue(rid,"Business","Customer requested a new appointment time: "+b.proposed)
    elif a=="start" and s=="confirmed":
        res=transition(rid,"in_progress","Business","work_started")
        queue(rid,"Customer","The business marked your appointment as started.")
    elif a=="complete" and s=="in_progress":
        res=transition(rid,"completed","Business","work_completed","Customer confirmation and payment are not assumed.")
        queue(rid,"Customer","The business marked the work complete. Contact them with any concerns.")
    elif a=="cancel" and s not in ("completed","cancelled","declined","unresponsive"):
        who=b.note.split(":",1)[0] if b.note.startswith(("Customer:","Business:")) else "Customer"
        res=transition(rid,"cancelled",who,"request_cancelled",b.note)
        queue(rid,"Business" if who=="Customer" else "Customer","Request cancelled. Reason: "+(b.note or "not provided"))
    elif a=="decline" and s in ("awaiting_business","offered"):
        res=transition(rid,"declined","Business","request_declined",b.note)
        queue(rid,"Customer","The business can't take this request. Please seek another provider.")
    elif a=="followup" and s in ("awaiting_business","offered","confirmed"):
        if r["followups"]>=2:raise HTTPException(409,"Follow-up limit reached; escalate to human.")
        res=transition(rid,s,"Zolly","followup_queued","No agreement inferred from silence.",{"followups":r["followups"]+1})
        recipient="Business" if s=="awaiting_business" else "Customer"
        queue(rid,recipient,"Reminder: please respond regarding request #"+str(rid)+".")
    elif a=="unresponsive" and s in ("awaiting_business","offered","confirmed") and r["followups"]>=2:
        res=transition(rid,"unresponsive","Zolly","no_response_escalation","Two follow-ups recorded. Human decision required.")
        queue(rid,"Business","Request #"+str(rid)+" needs review after no response.")
    elif a=="note":
        if not b.note.strip():raise HTTPException(400,"Note cannot be empty")
        res=transition(rid,s,"Business","note_recorded",b.note,{"owner_note":b.note})
    else:raise HTTPException(409,"Action not allowed for this stage or requires human review.")
    return res
@app.post("/api/demo/reset")
def reset():
    with guard,conn() as c:
        c.execute("DELETE FROM outbox")
        c.execute("DELETE FROM events")
        c.execute("DELETE FROM requests")
        c.commit()
    return {"ok":True}
@app.post("/api/demo/seed")
def seed():
    reset()
    scenarios=[
      {"customer":"Demo — Maya","phone":"000-000-0000","zip":"33139","issue":"My air conditioner is running but not cooling the house","preferred":"Tomorrow morning","urgency":"soon"},
      {"customer":"Demo — Alex","phone":"000-000-0000","zip":"33140","issue":"Kitchen sink pipe is leaking below the cabinet","preferred":"This week","urgency":"routine"},
      {"customer":"Demo — Sam","phone":"000-000-0000","zip":"33131","issue":"Smoke and sparks are coming from an electrical outlet","preferred":"Immediately","urgency":"urgent"}
    ]
    for x in scenarios:create(NewRequest(**x))
    return {"ok":True,"count":len(scenarios)}

@app.post("/api/demo/advance")
def advance():
    # Each press represents a hypothetical follow-up interval, not elapsed real time.
    changes=[]
    for r in query("SELECT * FROM requests ORDER BY id"):
        if r["status"] in ("awaiting_business","offered","confirmed"):
            if r["followups"]<2:
                action(r["id"],Step(action="followup"))
                changes.append({"id":r["id"],"action":"simulated_followup"})
            else:
                action(r["id"],Step(action="unresponsive"))
                changes.append({"id":r["id"],"action":"human_escalation"})
    return {"ok":True,"changes":changes,"simulated":True}
