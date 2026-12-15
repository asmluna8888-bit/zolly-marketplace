import os, base64, hmac, json, sqlite3, threading
from datetime import datetime, timezone
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

app=FastAPI(title="Zolly Marketplace — Private Demo")
DB=Path("/tmp/zolly_demo.sqlite3")
lock=threading.RLock()
TRADES=["HVAC","Plumbing","Cleaning","Electrical","Handyman","Painting","Pool care","Landscaping"]
SEEDS=[
("Coastal Climate","HVAC","33139,33140,33141,33130,33131",89),
("Biscayne Plumbing","Plumbing","33139,33140,33141,33130,33131",75),
("Freshline Cleaning","Cleaning","33139,33140,33141,33130,33131",0),
("Sparkline Electric","Electrical","33139,33140,33141,33130,33131",95),
("Miami Handyman","Handyman","33139,33140,33141,33130,33131",49),
("Coastal Painting","Painting","33139,33140,33141,33130,33131",0),
("Bluewater Pools","Pool care","33139,33140,33141,33130,33131",0),
("Greenway Lawn","Landscaping","33139,33140,33141,33130,33131",0),
("Harbor Air Care","HVAC","33139,33140,33141,33130,33131",0),
("Palm Cooling Co.","HVAC","33139,33140,33141,33130,33131",0)]
def init():
 with sqlite3.connect(DB) as c:
  c.executescript("""CREATE TABLE IF NOT EXISTS providers(id INTEGER PRIMARY KEY,name TEXT,trade TEXT,zips TEXT,visit REAL,available INTEGER DEFAULT 1);
  CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY AUTOINCREMENT,provider INTEGER,customer TEXT,zip TEXT,issue TEXT,slot TEXT,status TEXT DEFAULT 'requested',labor REAL DEFAULT 0,materials REAL DEFAULT 0,repeat INTEGER DEFAULT 0,paid INTEGER DEFAULT 0,created TEXT);
  CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY AUTOINCREMENT,job INTEGER,who TEXT,body TEXT,created TEXT); CREATE TABLE IF NOT EXISTS reviews(id INTEGER PRIMARY KEY AUTOINCREMENT,job INTEGER UNIQUE,provider INTEGER,stars INTEGER,body TEXT,created TEXT);""")
  if c.execute("SELECT COUNT(*) FROM providers").fetchone()[0]==0:
   c.executemany("INSERT INTO providers(name,trade,zips,visit) VALUES(?,?,?,?)",SEEDS)
init()
def now():return datetime.now(timezone.utc).isoformat(timespec="seconds")
def fetch(sql,args=()):
 with lock,sqlite3.connect(DB) as c:
  c.row_factory=sqlite3.Row
  return [dict(r) for r in c.execute(sql,args)]
def execute(sql,args=()):
 with lock,sqlite3.connect(DB) as c:
  cur=c.execute(sql,args);c.commit();return cur.lastrowid
# Public fictional sandbox only. Never use for real customer information.
def getjob(jid):
 rows=fetch("SELECT j.*,p.name as provider_name,p.trade FROM jobs j JOIN providers p ON j.provider=p.id WHERE j.id=?",(jid,))
 if not rows:raise HTTPException(404,"Job not found")
 return rows[0]
@app.get("/api/data")
def data():
 ps=fetch("SELECT * FROM providers ORDER BY id")
 jobs=fetch("SELECT j.*,p.name AS provider_name,p.trade FROM jobs j JOIN providers p ON p.id=j.provider ORDER BY j.id DESC")
 msgs=fetch("SELECT * FROM messages ORDER BY id")
 reviews=fetch("SELECT * FROM reviews ORDER BY id DESC")
 for j in jobs:
  j["messages"]=[m for m in msgs if m["job"]==j["id"]]
  j["total"]=round(j["labor"]+j["materials"],2)
  j["commission"]=round(j["labor"]*(0.08 if j["repeat"] else 0.10),2) if j["paid"] else 0
 for p in ps:
  own=[r["stars"] for r in reviews if r["provider"]==p["id"]]
  p["rating"]=round(sum(own)/len(own),1) if own else None
  p["review_count"]=len(own)
 for j in jobs:j["review"]=next((r for r in reviews if r["job"]==j["id"]),None)
 return {"demo":True,"trades":TRADES,"providers":ps,"jobs":jobs,"no_real_payments":True,"note":"All provider profiles are fictional; no verified credentials, real payments, or live messaging."}
class Booking(BaseModel):
 provider:int
 customer:str=Field(min_length=2,max_length=80)
 zip:str=Field(pattern=r"^\d{5}$")
 issue:str=Field(min_length=5,max_length=600)
 slot:str=Field(min_length=4,max_length=80)

@app.get("/api/match")
def match(trade:str,zip:str,urgent:bool=False):
 if trade not in TRADES:raise HTTPException(400,"Select a supported service")
 if len(zip)!=5 or not zip.isdigit():raise HTTPException(400,"Enter a 5-digit ZIP code")
 providers=fetch("SELECT * FROM providers WHERE trade=? AND available=1 ORDER BY id",(trade,))
 reviews=fetch("SELECT provider,stars FROM reviews")
 jobs=fetch("SELECT provider,status FROM jobs")
 matches=[]
 for p in providers:
  zones=p["zips"].split(",")
  if zip not in zones:continue
  reviews_for=[x["stars"] for x in reviews if x["provider"]==p["id"]]
  completed=sum(x["status"]=="paid" for x in jobs if x["provider"]==p["id"])
  active=sum(x["status"] in ("requested","accepted","quoted","approved","in_progress") for x in jobs if x["provider"]==p["id"])
  rating=(sum(reviews_for)/len(reviews_for)) if reviews_for else None
  quality=(sum(reviews_for)+4.2*5)/(len(reviews_for)+5)
  score=round(quality*10 - active*2.5 + min(completed,10)*0.4 + (3 if not reviews_for else 0),2)
  matches.append({"provider_id":p["id"],"name":p["name"],"trade":p["trade"],"review_count":len(reviews_for),"rating":round(rating,1) if rating else None,"active_jobs":active,"score":score,"reason":"Covers your ZIP, currently accepting requests"+(", and has customer reviews" if reviews_for else "; new provider opportunity"),"estimated_arrival":None,"verified":False})
 matches.sort(key=lambda m:(-m["score"],m["provider_id"]))
 return {"matches":matches[:5],"matched_on":["service category","service ZIP coverage","accepting requests","demo review history","open workload"],"distance_verified":False,"schedule_verified":False,"note":"Demo matching uses declared service ZIPs, not live travel times, actual calendars, or verified credentials. Contractor confirms any appointment."}
@app.post("/api/book")
def book(b:Booking):
 p=fetch("SELECT * FROM providers WHERE id=?",(b.provider,))
 if not p:raise HTTPException(404,"Provider not found")
 if b.zip not in p[0]["zips"].split(","):raise HTTPException(400,"Outside provider's service area")
 if not p[0]["available"]:raise HTTPException(400,"Provider unavailable")
 busy=fetch("SELECT id FROM jobs WHERE provider=? AND slot=? AND status NOT IN ('declined','cancelled','completed','paid')",(b.provider,b.slot))
 if busy:raise HTTPException(409,"This appointment slot already has a request")
 jid=execute("INSERT INTO jobs(provider,customer,zip,issue,slot,created) VALUES(?,?,?,?,?,?)",(b.provider,b.customer,b.zip,b.issue,b.slot,now()))
 return getjob(jid)
class Change(BaseModel):
 action:str
 labor:float=Field(default=0,ge=0,le=100000)
 materials:float=Field(default=0,ge=0,le=100000)
 repeat:bool=False
@app.post("/api/jobs/{jid}/action")
def action(jid:int,b:Change):
 j=getjob(jid)
 edges={"requested":{"accept":"accepted","decline":"declined","cancel":"cancelled"},"accepted":{"quote":"quoted","cancel":"cancelled"},"quoted":{"approve":"approved","cancel":"cancelled"},"approved":{"start":"in_progress","cancel":"cancelled"},"in_progress":{"complete":"completed"},"completed":{"pay":"paid"}}
 if b.action not in edges.get(j["status"],{}):raise HTTPException(409,"Action not allowed for current job status")
 if b.action=="quote":
  if b.labor+b.materials<=0:raise HTTPException(400,"Quote must have a value")
  execute("UPDATE jobs SET status='quoted',labor=?,materials=?,repeat=? WHERE id=?",(round(b.labor,2),round(b.materials,2),int(b.repeat),jid))
 else:
  status=edges[j["status"]][b.action]
  execute("UPDATE jobs SET status=?,paid=? WHERE id=?",(status,int(status=="paid"),jid))
 return getjob(jid)
class Message(BaseModel):
 who:str=Field(pattern="^(Homeowner|Contractor)$")
 body:str=Field(min_length=1,max_length=1000)
@app.post("/api/jobs/{jid}/message")
def message(jid:int,b:Message):
 getjob(jid)
 execute("INSERT INTO messages(job,who,body,created) VALUES(?,?,?,?)",(jid,b.who,b.body,now()))
 return {"ok":True}
@app.post("/api/reset")
def reset():
 with lock,sqlite3.connect(DB) as c:
  c.executescript("DELETE FROM reviews; DELETE FROM messages; DELETE FROM jobs; UPDATE providers SET available=1; DELETE FROM sqlite_sequence WHERE name IN ('jobs','messages','reviews');")
 return {"ok":True}

class Availability(BaseModel):
 available:bool
@app.post("/api/providers/{pid}/availability")
def availability(pid:int,b:Availability):
 if not fetch("SELECT id FROM providers WHERE id=?",(pid,)):raise HTTPException(404,"Provider not found")
 execute("UPDATE providers SET available=? WHERE id=?",(int(b.available),pid))
 return {"ok":True,"available":b.available}
class Review(BaseModel):
 stars:int=Field(ge=1,le=5)
 body:str=Field(min_length=8,max_length=600)
@app.post("/api/jobs/{jid}/review")
def review(jid:int,b:Review):
 j=getjob(jid)
 if j["status"]!="paid":raise HTTPException(409,"Review allowed after simulated payment only")
 if fetch("SELECT id FROM reviews WHERE job=?",(jid,)):raise HTTPException(409,"This job already has a review")
 execute("INSERT INTO reviews(job,provider,stars,body,created) VALUES(?,?,?,?,?)",(jid,j["provider"],b.stars,b.body,now()))
 return {"ok":True}
@app.get("/api/health")
def health():return {"ok":True,"demo":True}
@app.get("/",response_class=HTMLResponse)
def home():return HTML
HTML=r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#102e29"><title>Zolly — Find help. Get it done.</title>
<style>
:root{font-family:Inter,system-ui,-apple-system,Segoe UI,sans-serif;color:#132723;background:#f4f7f6}*{box-sizing:border-box}body{margin:0}button,input,select,textarea{font:inherit}button{cursor:pointer}header{background:#102e29;color:#fff;padding:17px max(20px,calc((100vw - 1120px)/2));display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap}.logo{font-size:27px;font-weight:850;letter-spacing:-1.5px}.logo span{color:#56e2b2}.tag{font-size:11px;background:#245449;border:1px solid #36775e;padding:5px 9px;border-radius:20px;color:#c5f5df}nav{display:flex;gap:7px}nav button{color:#cce5da;background:transparent;border:1px solid #37584e;border-radius:9px;padding:10px 14px}nav button.active{color:#102e29;background:#a4f4d0;font-weight:700}main{max-width:1120px;margin:auto;padding:26px 18px 75px}.hero{background:linear-gradient(115deg,#11372f,#1d6651);border-radius:18px;color:white;padding:34px;margin-bottom:20px}.hero h1{font-size:clamp(28px,5vw,45px);letter-spacing:-1px;line-height:1.12;margin:0 0 10px}.hero p{color:#dcf5e9;max-width:620px;margin:0}.eyebrow{font-size:12px;color:#65eac0;letter-spacing:.15em;text-transform:uppercase;font-weight:750;margin-bottom:12px}.section{margin:22px 0 12px;display:flex;align-items:center;justify-content:space-between;gap:12px}h2{font-size:21px;letter-spacing:-.5px;margin:0}h3{margin:0 0 7px}p{line-height:1.5}.muted{color:#667972;font-size:14px}.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:15px}.card{background:white;border:1px solid #dfe9e4;border-radius:15px;padding:19px;box-shadow:0 3px 14px #0d37290a}.card p{margin:5px 0 14px}.pill{font-size:11px;letter-spacing:.02em;background:#e5f7ef;color:#246a4d;border-radius:30px;padding:5px 9px;font-weight:700;display:inline-block}.warn{color:#996000;background:#fff3d5}.red{color:#9f2839;background:#ffeced}.primary{background:#12664d;color:white;border:0;border-radius:9px;padding:11px 15px;font-weight:700}.secondary{background:white;border:1px solid #d5e2db;color:#194b3e;border-radius:9px;padding:10px 13px}.primary:disabled,.secondary:disabled{opacity:.5;cursor:not-allowed}.formrow{display:flex;flex-wrap:wrap;gap:10px;align-items:end}.field{display:flex;flex-direction:column;gap:5px;flex:1;min-width:155px}.field label{color:#566e64;font-size:12px;font-weight:700}input,select,textarea{padding:11px;border-radius:9px;border:1px solid #c8dbd1;background:white;width:100%;color:#19352b}textarea{min-height:85px}.alert{background:#fff5df;border:1px solid #f1db9d;border-radius:10px;padding:12px 15px;font-size:13px;color:#745412;margin-bottom:18px}.two{display:grid;grid-template-columns:1fr 1fr;gap:18px}.stat{font-size:29px;font-weight:850;color:#174b3c;margin:5px 0}.line{border-top:1px solid #e4ebe6;margin:12px 0}.actions{display:flex;flex-wrap:wrap;gap:7px;margin-top:13px}.mini{font-size:12px}.job{margin-bottom:13px}.modalbg{position:fixed;inset:0;background:#122b2399;display:grid;place-items:center;padding:20px;z-index:5}.modal{background:white;padding:25px;border-radius:17px;width:min(550px,100%);max-height:90vh;overflow:auto}.modal h2{margin-bottom:12px}.hide{display:none!important}.empty{text-align:center;padding:40px 16px;border:1px dashed #bed7c9;border-radius:13px;color:#657d70}.footer{font-size:12px;color:#667b6f;text-align:center;margin-top:40px}.success{background:#e7f7ee;color:#18734b;padding:11px;border-radius:10px;margin-bottom:12px}.error{background:#ffe9e9;color:#a52137;padding:11px;border-radius:10px;margin-bottom:12px}#notice{position:fixed;bottom:17px;right:17px;max-width:380px;background:#173d31;color:white;padding:14px 18px;border-radius:12px;box-shadow:0 10px 35px #1235;z-index:10}@media(max-width:760px){.grid{grid-template-columns:1fr}.two{grid-template-columns:1fr}main{padding:18px 14px 50px}header{padding:15px}nav{width:100%;display:grid;grid-template-columns:repeat(3,1fr)}nav button{font-size:12px;padding:9px 5px}.hero{padding:24px}.formrow>*{min-width:135px}}

:root{--ink:#152a32;--navy:#112b39;--mint:#18a777;--border:#e0e9e7}
body{background:#f7f9f9;color:var(--ink)}
header{background:#fff;color:#16332f;border-bottom:1px solid #e2ece9;position:sticky;top:0;z-index:4;box-shadow:0 2px 18px #1236290b}
.logo{color:#112f2b}.logo span{color:#22b784}header .tag{background:#eefbf5;color:#207351;border:1px solid #d0eadc}
nav button{color:#44605a;border:0;background:#f4f8f6}nav button.active{background:#173f36;color:white}
main{max-width:1180px;padding-top:24px}.alert{background:#fff8e8;border:1px solid #f3e3bd;color:#73531a}
.hero{background:linear-gradient(110deg,#0f3f36 4%,#116957 100%);box-shadow:0 16px 45px #0c43351c;padding:42px;border-radius:22px}
.hero h1{font-size:clamp(34px,4.5vw,52px)}.hero p{font-size:16px}
.card{border:1px solid #e1eae7;box-shadow:0 4px 24px #15392c09;border-radius:17px;transition:box-shadow .2s}.card:hover{box-shadow:0 8px 28px #1a3d3212}
.primary{background:#137c5b;border-radius:11px;padding:12px 17px}.primary:hover{background:#0d684b}
.secondary{border-radius:11px;padding:11px 15px}.secondary:hover{background:#eaf5f1}
h2{font-size:23px}.field label{font-size:13px}.tagline{font-size:13px;font-weight:700;color:#227b60;letter-spacing:.07em;text-transform:uppercase}
.protop{display:flex;justify-content:space-between;gap:12px;align-items:flex-start}.avatar{width:46px;height:46px;border-radius:13px;background:linear-gradient(135deg,#d7f8e6,#b9e3d6);color:#155943;display:flex;align-items:center;justify-content:center;font-size:22px;flex-shrink:0}
.probox{display:flex;gap:12px;align-items:center}.reviewline{color:#c8811c;font-size:13px;font-weight:700}.trust{display:flex;flex-wrap:wrap;gap:8px;color:#496a60;font-size:12px;margin:13px 0}.trust span{background:#f0f7f3;padding:7px 9px;border-radius:7px}
.steps{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:18px}.step{border-radius:30px;background:#eef4f1;padding:8px 13px;color:#547169;font-size:12px;font-weight:700}.step.on{background:#d5f5e6;color:#176446}
.hero-small{padding:28px 34px}.hero-small h1{font-size:35px}
.smallcaps{font-size:12px;text-transform:uppercase;letter-spacing:.08em;font-weight:800;color:#558071}
.selectcard{padding:14px;border:1px solid #d9e7df;border-radius:11px;background:#fbfdfb;display:flex;gap:12px;align-items:center;justify-content:space-between;margin:10px 0}.selectcard strong{font-size:15px}
.project{background:#fff;border:1px solid #e2eae5;border-radius:16px;padding:19px;margin-bottom:13px}
.project-header{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}.stage{display:flex;gap:4px;margin:17px 0}.stage span{flex:1;height:5px;background:#e4ece9;border-radius:30px}.stage span.done{background:#27b37b}
.toolbar{display:flex;flex-wrap:wrap;gap:10px;align-items:flex-end;margin:18px 0}.toolbar .field{max-width:240px}
.metric{font-size:34px;font-weight:800;margin:5px 0}.muted{color:#5b716a}.pricingnote{border:1px solid #d1e6db;background:#f5fbf7;padding:12px;border-radius:11px;font-size:13px;color:#306a53}
.timeline{border-left:2px solid #bcebd1;margin:12px 0 12px 10px;padding-left:17px}.timeline p{margin:8px 0;color:#57746a;font-size:13px}
#notice{background:#103f31}.modal{max-width:580px}.modalbg{backdrop-filter:blur(4px)}
.sr-only{position:absolute;left:-10000px}
@media(max-width:760px){header{gap:12px}.hero{padding:27px 22px}.hero h1{font-size:35px}.hero-small h1{font-size:29px}.grid{grid-template-columns:1fr}.modal{padding:20px}.toolbar .field{max-width:none}.section h2{font-size:20px}.trust{gap:4px}}

.match-results{margin-top:24px;padding-top:18px;border-top:1px solid #d9e8e0}
.match-heading{display:flex;align-items:start;justify-content:space-between;gap:14px;flex-wrap:wrap;margin-bottom:17px}.match-status{color:#236c50;background:#e9f8ef;padding:8px 12px;border-radius:100px;font-size:12px;font-weight:700}
.match-primary{display:grid;grid-template-columns:1fr 1fr;gap:14px;align-items:stretch}
.match-choice{display:block;width:100%;text-align:left;background:#fff;border:1.5px solid #dae7df;border-radius:15px;padding:19px;color:inherit;box-shadow:none;transition:border-color .15s,background .15s}
.match-choice.chosen{border-color:#16a875;background:#f4fcf8;box-shadow:0 0 0 2px #ccefe0}
.match-choice:focus-visible{outline:3px solid #57ba95;outline-offset:2px}.match-card-head{display:flex;justify-content:space-between;align-items:start;gap:10px}
.match-radio{flex-shrink:0;display:grid;place-items:center;width:25px;height:25px;border:2px solid #93b9a8;border-radius:50%;color:white;background:white;font-size:13px;font-weight:800}.chosen .match-radio{background:#149467;border-color:#149467}
.match-signals{display:flex;gap:7px;flex-wrap:wrap;margin-top:15px}.match-signals span{background:#eaf6ef;color:#315b48;font-size:11px;padding:7px 9px;border-radius:6px}
.match-why{padding:21px;background:#f2f8f5;border-radius:15px;border:1px solid #ddece3}.reason-list{display:grid;gap:9px;margin-top:15px}.reason-list span{font-size:13px;color:#2b5b48}
.match-alternatives{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}.match-disclosure{font-size:12px;line-height:1.65;color:#50685f;background:#fff8e8;border:1px solid #ecdfb9;border-radius:11px;padding:13px;margin-top:17px}
.match-approval{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap;padding:17px 0 0}
@media(max-width:720px){.match-primary,.match-alternatives{grid-template-columns:1fr}.match-choice{padding:16px}.match-approval .primary{width:100%}}
</style></head><body>
<header><div><span class="logo">zolly<span>.</span></span> <span class="tag">PRIVATE DEMO</span></div><nav><button id="tab-home" onclick="tab='home';render()" class="active">Find services</button><button id="tab-pro" onclick="tab='pro';render()">For pros</button><button id="tab-admin" onclick="tab='admin';render()">Operations</button></nav></header>
<main><div class="alert"><b>Testing only.</b> Fictional professionals. No real bookings, verified licenses, money transfers, or customer notifications. Avoid entering real personal information.</div><div id="view"></div><div class="footer">Zolly Marketplace · Interactive private test environment · 10% new-job / 8% repeat-job commission on labor</div></main><div id="modal" class="modalbg hide"></div><div id="notice" class="hide"></div>
<script>
let tab='home',trade='',zip='33139',state={providers:[],jobs:[]};const $=s=>document.querySelector(s);const money=n=>'$'+Number(n||0).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));const byId=id=>state.jobs.find(j=>j.id===id);const names={requested:'Requested',accepted:'Accepted',quoted:'Quote ready',approved:'Quote approved',in_progress:'In progress',completed:'Completed',paid:'Paid',declined:'Declined',cancelled:'Cancelled'};
function flash(msg){$('#notice').textContent=msg;$('#notice').classList.remove('hide');setTimeout(()=>$('#notice').classList.add('hide'),3500)}
async function api(url,method='GET',data){const r=await fetch(url,{method,headers:{'Content-Type':'application/json'},body:data?JSON.stringify(data):undefined});const j=await r.json();if(!r.ok)throw Error(typeof j.detail==='string'?j.detail:j.message||'Request failed');return j}
async function refresh(){state=await api('/api/data');render()}
function filters(){return '<div class="card formrow"><div class="field"><label>What do you need?</label><select id="trade" onchange="trade=this.value;render()"><option value="">All services</option>'+state.trades.map(t=>'<option '+(trade===t?'selected':'')+'>'+esc(t)+'</option>').join('')+'</select></div><div class="field"><label>ZIP code</label><input id="zip" value="'+esc(zip)+'" maxlength="5" inputmode="numeric" onchange="zip=this.value;render()"></div></div>'}
function providerCard(p){const covers=p.zips.split(',').includes(zip);return '<div class="card"><span class="pill">'+esc(p.trade)+'</span><h3 style="margin-top:12px">'+esc(p.name)+'</h3><p class="muted">Miami service professional · Fictional demo profile</p><div class="line"></div><p class="mini">Pricing: <b>Quoted by contractor for each job</b></p><p class="mini">'+(covers?'✓ Serves ZIP '+esc(zip):'Outside current demo coverage')+'</p><button class="primary" '+(!covers?'disabled':'')+' onclick="booking('+p.id+')">Request service</button></div>'}
function home(){const pros=state.providers.filter(p=>(!trade||p.trade===trade));return '<div class="hero"><div class="eyebrow">Home services, made simple</div><h1>Find the right pro.<br>Get it taken care of.</h1><p>Compare local services, request an appointment, review an estimate and manage your job in one place.</p></div>'+filters()+'<div class="section"><h2>Available services</h2><span class="muted">'+pros.filter(p=>p.zips.split(',').includes(zip)).length+' in your ZIP</span></div><div class="grid">'+pros.map(providerCard).join('')+'</div><div class="section"><h2>My service requests</h2></div>'+(state.jobs.length?state.jobs.map(j=>jobCard(j,'home')).join(''):'<div class="empty">When you request a service, it will appear here.</div>')}
function jobCard(j,role){let btns='';const buttons=(a,label)=>'<button class="secondary" onclick="act('+j.id+',\''+a+'\')">'+label+'</button>';
if(role==='home'){if(j.status==='quoted')btns+=buttons('approve','Approve quote');if(['requested','accepted','quoted','approved'].includes(j.status))btns+=buttons('cancel','Cancel');if(j.status==='completed')btns+=buttons('pay','Simulate payment');btns+='<button class="secondary" onclick="conversation('+j.id+',\'Homeowner\')">Messages</button>'}
if(role==='pro'){if(j.status==='requested')btns+=buttons('accept','Accept')+buttons('decline','Decline');if(j.status==='accepted')btns+='<button class="primary" onclick="quote('+j.id+')">Prepare quote</button>';if(j.status==='approved')btns+=buttons('start','Start job');if(j.status==='in_progress')btns+=buttons('complete','Mark completed');btns+='<button class="secondary" onclick="conversation('+j.id+',\'Contractor\')">Messages</button>'}
return '<div class="card job"><div style="display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap"><div><b>#'+j.id+' · '+esc(j.provider_name)+'</b><p class="muted" style="margin:4px 0">Customer: '+esc(j.customer)+' · '+esc(j.zip)+' · '+esc(j.slot)+'</p></div><span class="pill '+(['declined','cancelled'].includes(j.status)?'red':'')+'">'+names[j.status]+'</span></div><p>'+esc(j.issue)+'</p>'+(j.labor+j.materials?'<p class="mini">Quote: <b>'+money(j.total)+'</b> · Labor '+money(j.labor)+' · Materials '+money(j.materials)+(j.paid?' · Zolly commission '+money(j.commission):'')+'</p>':'')+'<div class="actions">'+btns+'</div></div>'}
function pro(){return '<div class="hero"><div class="eyebrow">Zolly for professionals</div><h1>More work. Less paperwork.</h1><p>Manage your service requests and estimates in one place. No subscription fee in the proposed business model.</p></div><div class="section"><h2>Incoming jobs & work queue</h2><span class="pill">Demo contractor view</span></div>'+(state.jobs.length?state.jobs.map(j=>jobCard(j,'pro')).join(''):'<div class="empty">No service requests yet. Create one from the homeowner view to test the full workflow.</div>')+'<div class="section"><h2>Provider roster</h2></div><div class="grid">'+state.providers.map(p=>'<div class="card"><span class="pill">'+esc(p.trade)+'</span><h3 style="margin-top:12px">'+esc(p.name)+'</h3><p class="muted">Demo availability: '+(p.available?'Accepting requests':'Unavailable')+'</p><p class="muted">Visit fee: '+money(p.visit)+'</p></div>').join('')+'</div>'}
function admin(){const paid=state.jobs.filter(j=>j.paid);const revenue=paid.reduce((a,j)=>a+j.commission,0);return '<div class="hero"><div class="eyebrow">Marketplace control center</div><h1>Every job. One clear view.</h1><p>Monitor completed jobs, commission revenue and the end-to-end marketplace experience.</p></div><div class="grid"><div class="card"><span class="muted">Service requests</span><div class="stat">'+state.jobs.length+'</div></div><div class="card"><span class="muted">Paid jobs (simulated)</span><div class="stat">'+paid.length+'</div></div><div class="card"><span class="muted">Commission (simulated)</span><div class="stat">'+money(revenue)+'</div></div></div><div class="section"><h2>Transaction activity</h2><button class="secondary" onclick="reset()">Reset demo</button></div>'+(state.jobs.length?state.jobs.map(j=>jobCard(j,'admin')).join(''):'<div class="empty">No activity yet. Use Find services to run a test booking.</div>')+'<div class="alert" style="margin-top:20px">Commission rules: 10% of labor on a first job, 8% on repeat jobs. Real payment processing, identity checks, legal review and support workflows are not connected yet.</div>'}
function render(){document.querySelectorAll('nav button').forEach(b=>b.classList.remove('active'));$('#tab-'+tab).classList.add('active');$('#view').innerHTML=tab==='home'?home():tab==='pro'?pro():admin()}
function show(html){$('#modal').innerHTML='<div class="modal">'+html+'</div>';$('#modal').classList.remove('hide')}
function closeModal(){$('#modal').classList.add('hide')}
function booking(id){const p=state.providers.find(x=>x.id===id);show('<h2>Request '+esc(p.trade)+' service</h2><p class="muted">With '+esc(p.name)+'. This is a fictional demonstration.</p><form id="bookForm"><div class="field"><label>Test customer name</label><input name="customer" value="Demo Customer" required></div><div class="field"><label>ZIP</label><input name="zip" value="'+esc(zip)+'" maxlength="5" required></div><div class="field"><label>Describe the service needed</label><textarea name="issue" required>Air conditioner is not cooling properly</textarea></div><div class="field"><label>Preferred appointment</label><input name="slot" type="datetime-local" required></div><div class="actions"><button class="primary">Submit request</button><button class="secondary" type="button" onclick="closeModal()">Cancel</button></div></form>');$('#bookForm').onsubmit=async e=>{e.preventDefault();const f=new FormData(e.target);try{await api('/api/book','POST',{provider:id,customer:f.get('customer'),zip:f.get('zip'),issue:f.get('issue'),slot:f.get('slot')});closeModal();flash('Request created');await refresh()}catch(x){flash(x.message)}}}
async function act(id,action){try{await api('/api/jobs/'+id+'/action','POST',{action});flash('Job updated');await refresh()}catch(e){flash(e.message)}}
function quote(id){show('<h2>Prepare itemized estimate</h2><form id="quoteForm"><div class="field"><label>Labor ($)</label><input name="labor" type="number" min="0" step=".01" placeholder="Set labor price" required></div><div class="field"><label>Materials ($)</label><input name="materials" type="number" min="0" step=".01" value="0" required></div><label class="mini"><input type="checkbox" name="repeat" style="width:auto"> Repeat customer (8% labor commission)</label><div class="actions"><button class="primary">Send estimate</button><button type="button" class="secondary" onclick="closeModal()">Cancel</button></div></form>');$('#quoteForm').onsubmit=async e=>{e.preventDefault();const f=new FormData(e.target);try{await api('/api/jobs/'+id+'/action','POST',{action:'quote',labor:Number(f.get('labor')),materials:Number(f.get('materials')),repeat:f.has('repeat')});closeModal();flash('Estimate submitted');await refresh()}catch(x){flash(x.message)}}}
function conversation(id,who){const j=byId(id);show('<h2>Job #'+id+' messages</h2><div style="max-height:250px;overflow:auto">'+(j.messages.length?j.messages.map(m=>'<div class="card" style="padding:10px;margin-bottom:8px"><b>'+esc(m.who)+'</b><p style="margin:4px 0">'+esc(m.body)+'</p></div>').join(''):'<p class="muted">No messages yet.</p>')+'</div><form id="messageForm"><textarea name="body" placeholder="Write a message..." required></textarea><div class="actions"><button class="primary">Send message</button><button type="button" class="secondary" onclick="closeModal()">Close</button></div></form>');$('#messageForm').onsubmit=async e=>{e.preventDefault();try{await api('/api/jobs/'+id+'/message','POST',{who,body:new FormData(e.target).get('body')});await refresh();conversation(id,who)}catch(x){flash(x.message)}}}
async function reset(){if(!confirm('Reset all simulated jobs and messages?'))return;await api('/api/reset','POST');flash('Demo reset');await refresh()}

const I={HVAC:'❄',Plumbing:'◉',Cleaning:'✧',Electrical:'ϟ',Handyman:'⚒',Painting:'▤','Pool care':'≈',Landscaping:'❀'};
let jobFilter='all',proFilter='all',chosenProvider=1;
function stars(p){return p.review_count?'<span class="reviewline">★ '+p.rating+' · '+p.review_count+' completed-job review'+(p.review_count===1?'':'s')+'</span>':'<span class="muted mini">New on Zolly · No reviews yet</span>'}
function providerTile(p){const covers=p.zips.split(',').includes(zip),okay=!!p.available&&covers;return '<article class="card"><div class="protop"><div class="probox"><div class="avatar">'+(I[p.trade]||'✧')+'</div><div><div class="smallcaps">'+esc(p.trade)+'</div><h3 style="margin:5px 0">'+esc(p.name)+'</h3>'+stars(p)+'</div></div><span class="pill '+(okay?'':'warn')+'">'+(okay?'Taking requests':'Not available')+'</span></div><div class="trust"><span>📍 Miami demo area</span><span>✓ Quote before work</span><span>↻ In-app updates</span></div><div class="line"></div><div style="display:flex;justify-content:space-between;align-items:end;gap:10px"><div><span class="muted mini">Job-specific pricing</span><div style="font-size:18px;font-weight:800">Contractor sets price</div></div><button class="primary" '+(!okay?'disabled':'')+' onclick="booking('+p.id+')">Request quote →</button></div><p class="muted mini" style="margin:12px 0 0">Demo profile. Provider identity and licensing have not been verified.</p></article>'}
home=function(){const ps=state.providers.filter(p=>!trade||p.trade===trade);return '<section class="hero"><div class="eyebrow">THE EASY WAY TO GET IT DONE</div><h1>Great help for<br>the work that matters.</h1><p>Tell us what needs fixing. Compare local specialists, coordinate the appointment, and keep every detail in one place.</p><div class="trust" style="margin-top:23px;color:#d9f7e7"><span style="background:#ffffff1f;color:white">01 · Find a pro</span><span style="background:#ffffff1f;color:white">02 · Approve a quote</span><span style="background:#ffffff1f;color:white">03 · Get it done</span></div></section><div class="section"><h2>What can we help with?</h2><span class="muted">Pick a service to narrow your search</span></div><div class="toolbar"><div class="field" style="flex:2"><label>Service category</label><select id="trade" onchange="trade=this.value;render()"><option value="">All home services</option>'+state.trades.map(t=>'<option '+(trade===t?'selected':'')+'>'+esc(t)+'</option>').join('')+'</select></div><div class="field"><label>Service ZIP code</label><input id="zip" value="'+esc(zip)+'" inputmode="numeric" maxlength="5" onchange="zip=this.value;render()" aria-label="ZIP code"></div><div class="field"><label>Sort by</label><select id="sortpros" onchange="window.sortMode=this.value;render()"><option value="recommended">Recommended</option><option value="low" '+(window.sortMode==='low'?'selected':'')+'>Lowest visit fee</option><option value="reviews" '+(window.sortMode==='reviews'?'selected':'')+'>Most reviewed</option></select></div></div><div class="section"><h2>Explore professionals</h2><span class="muted">'+ps.filter(p=>p.available&&p.zips.split(',').includes(zip)).length+' taking requests in '+esc(zip)+'</span></div><div class="grid">'+(ps.length?ps.sort((a,b)=>window.sortMode==='low'?a.visit-b.visit:window.sortMode==='reviews'?b.review_count-a.review_count:a.id-b.id).map(providerTile).join(''):'<div class="empty">No providers in this category. Choose another service.</div>')+'</div><div class="section"><h2>Your service activity</h2><span class="muted">Track every step here</span></div>'+(state.jobs.length?state.jobs.map(j=>jobCard(j,'home')).join(''):'<div class="empty"><h3>No projects yet</h3><p>Choose a professional above and create a test request to see the complete booking journey.</p></div>')}
function jobActions(j,role){let btn='';
if(role==='home'){if(j.status==='quoted')btn+='<button class="primary" onclick="act('+j.id+',\'approve\')">Approve '+money(j.total)+'</button>';if(['requested','accepted','quoted','approved'].includes(j.status))btn+='<button class="secondary" onclick="act('+j.id+',\'cancel\')">Cancel request</button>';if(j.status==='completed')btn+='<button class="primary" onclick="confirmPay('+j.id+')">Simulate payment</button>';if(j.status==='paid'&&!j.review)btn+='<button class="primary" onclick="reviewForm('+j.id+')">Leave a review</button>';btn+='<button class="secondary" onclick="conversation('+j.id+',\'Homeowner\')">Messages ('+j.messages.length+')</button>'}
if(role==='pro'){if(j.status==='requested')btn+='<button class="primary" onclick="act('+j.id+',\'accept\')">Accept request</button><button class="secondary" onclick="act('+j.id+',\'decline\')">Decline</button>';if(j.status==='accepted')btn+='<button class="primary" onclick="quote('+j.id+')">Send an estimate</button>';if(j.status==='approved')btn+='<button class="primary" onclick="act('+j.id+',\'start\')">Start work</button>';if(j.status==='in_progress')btn+='<button class="primary" onclick="act('+j.id+',\'complete\')">Mark work complete</button>';btn+='<button class="secondary" onclick="conversation('+j.id+',\'Contractor\')">Messages ('+j.messages.length+')</button>'}
return btn}
jobCard=function(j,role){let step=['requested','accepted','quoted','approved','in_progress','completed','paid'].indexOf(j.status);if(['declined','cancelled'].includes(j.status))step=0;return '<article class="project"><div class="project-header"><div><div class="smallcaps">Job #'+j.id+' · '+esc(j.trade)+'</div><h3 style="margin:6px 0">'+esc(j.provider_name)+'</h3><div class="muted mini">'+esc(j.customer)+' · '+esc(j.zip)+' · '+esc(j.slot).replace('T',' at ')+'</div></div><span class="pill '+(['cancelled','declined'].includes(j.status)?'red':'')+'">'+(names[j.status]||j.status)+'</span></div><div class="stage" aria-label="Booking progress">'+Array.from({length:7},(_,i)=>'<span class="'+(i<=step?'done':'')+'"></span>').join('')+'</div><p>'+esc(j.issue)+'</p>'+(j.labor+j.materials?'<div class="pricingnote">Approved quote details · Labor <b>'+money(j.labor)+'</b> + Materials <b>'+money(j.materials)+'</b> = <b>'+money(j.total)+'</b>'+(j.paid?' · Platform commission '+money(j.commission):'')+'</div>':'<p class="muted mini">A detailed price will be prepared by the contractor after accepting.</p>')+(j.review?'<p class="reviewline">★ '+j.review.stars+'/5 · '+esc(j.review.body)+'</p>':'')+'<div class="actions">'+jobActions(j,role)+'</div></article>'}
pro=function(){let selected=state.providers.find(p=>p.id===chosenProvider)||state.providers[0];chosenProvider=selected.id;const jobs=state.jobs.filter(j=>j.provider===selected.id&&(proFilter==='all'||(proFilter==='active'?!['paid','declined','cancelled'].includes(j.status):j.status===proFilter)));const paid=state.jobs.filter(j=>j.provider===selected.id&&j.paid);return '<section class="hero hero-small"><div class="eyebrow">FOR SERVICE PROFESSIONALS</div><h1>Your work. Organized.</h1><p>Requests, estimates, messages, job progress and earnings in one focused work queue.</p></section><div class="toolbar"><div class="field" style="flex:2"><label>Demo contractor account</label><select onchange="chosenProvider=Number(this.value);render()">'+state.providers.map(p=>'<option value="'+p.id+'" '+(p.id===selected.id?'selected':'')+'>'+esc(p.name)+' · '+esc(p.trade)+'</option>').join('')+'</select></div><div class="field"><label>Job status</label><select onchange="proFilter=this.value;render()"><option value="all">All jobs</option><option value="active" '+(proFilter==='active'?'selected':'')+'>Active jobs</option><option value="paid" '+(proFilter==='paid'?'selected':'')+'>Paid jobs</option></select></div></div><div class="grid"><div class="card"><div class="muted mini">Assigned requests</div><div class="metric">'+state.jobs.filter(j=>j.provider===selected.id).length+'</div></div><div class="card"><div class="muted mini">Paid jobs</div><div class="metric">'+paid.length+'</div></div><div class="card"><div class="muted mini">Gross demo job value</div><div class="metric">'+money(paid.reduce((v,j)=>v+j.total,0))+'</div></div></div><div class="section"><h2>Business availability</h2><span class="muted">Only providers accepting requests appear as bookable</span></div><div class="card" style="display:flex;justify-content:space-between;gap:15px;align-items:center;flex-wrap:wrap"><div><b>'+esc(selected.name)+'</b><p class="muted mini" style="margin:3px 0">ZIP coverage: '+esc(selected.zips.split(',').join(' · '))+'</p></div><button class="'+(selected.available?'secondary':'primary')+'" onclick="toggleProvider('+selected.id+','+(!selected.available)+')">'+(selected.available?'Pause new requests':'Resume new requests')+'</button></div><div class="section"><h2>Job pipeline</h2><span class="muted">'+jobs.length+' jobs</span></div>'+(jobs.length?jobs.map(j=>jobCard(j,'pro')).join(''):'<div class="empty"><h3>All caught up</h3><p>Switch to Find services and submit a test request to this contractor.</p></div>')}
admin=function(){const paid=state.jobs.filter(j=>j.paid),rev=paid.reduce((s,j)=>s+j.commission,0),gross=paid.reduce((s,j)=>s+j.total,0),unpaid=state.jobs.filter(j=>!['paid','declined','cancelled'].includes(j.status)).length;return '<section class="hero hero-small"><div class="eyebrow">ZOLLY OPERATIONS</div><h1>One marketplace. Full visibility.</h1><p>Follow each booking, identify unfinished requests, and see exactly how commissions are calculated.</p></section><div class="grid"><div class="card"><span class="muted mini">Total bookings</span><div class="metric">'+state.jobs.length+'</div></div><div class="card"><span class="muted mini">Open jobs</span><div class="metric">'+unpaid+'</div></div><div class="card"><span class="muted mini">Paid bookings</span><div class="metric">'+paid.length+'</div></div><div class="card"><span class="muted mini">Customer payments · simulated</span><div class="metric">'+money(gross)+'</div></div><div class="card"><span class="muted mini">Zolly commissions · simulated</span><div class="metric">'+money(rev)+'</div></div><div class="card"><span class="muted mini">Joined demo providers</span><div class="metric">'+state.providers.length+'</div></div></div><div class="section"><h2>Job ledger</h2><button class="secondary" onclick="reset()">↻ Reset all test data</button></div>'+(state.jobs.length?state.jobs.map(j=>jobCard(j,'admin')).join(''):'<div class="empty">No transactions in this demo session.</div>')+'<div class="pricingnote">These are simulated commissions, not real income. There is no payment processor, real contractor verification, real notification delivery, escrow or dispute handling yet.</div>'}
async function toggleProvider(id,available){try{await api('/api/providers/'+id+'/availability','POST',{available});flash('Provider availability updated');await refresh()}catch(e){flash(e.message)}}
function confirmPay(id){show('<h2>Test checkout</h2><p class="muted">This is a simulated payment. No card is charged and no money moves.</p><div class="selectcard"><b>Job #'+id+' total</b><strong>'+money(byId(id).total)+'</strong></div><div class="actions"><button class="primary" onclick="closeModal();act('+id+',\'pay\')">Confirm simulated payment</button><button class="secondary" onclick="closeModal()">Cancel</button></div>')}
function reviewForm(id){show('<h2>Review your experience</h2><p class="muted">Reviews are attached to paid demo jobs and appear on provider profiles.</p><form id="reviewForm"><div class="field"><label>Overall rating</label><select name="stars"><option value="5">★★★★★ · Excellent</option><option value="4">★★★★ · Good</option><option value="3">★★★ · Okay</option><option value="2">★★ · Poor</option><option value="1">★ · Very poor</option></select></div><div class="field"><label>Your feedback</label><textarea name="body" minlength="8" required placeholder="What went well? What could be better?"></textarea></div><div class="actions"><button class="primary">Publish test review</button><button class="secondary" type="button" onclick="closeModal()">Cancel</button></div></form>');$('#reviewForm').onsubmit=async e=>{e.preventDefault();const f=new FormData(e.target);try{await api('/api/jobs/'+id+'/review','POST',{stars:Number(f.get('stars')),body:f.get('body')});closeModal();flash('Review saved');await refresh()}catch(x){flash(x.message)}}}
booking=function(id){let p=state.providers.find(x=>x.id===id);let step=1;let values={customer:'Demo Customer',zip:zip,issue:'',slot:''};function wizard(){show('<div class="steps"><span class="step '+(step===1?'on':'')+'">1 · Your request</span><span class="step '+(step===2?'on':'')+'">2 · Appointment</span><span class="step '+(step===3?'on':'')+'">3 · Review</span></div><h2>'+esc(p.name)+'</h2><p class="muted">Request a '+esc(p.trade)+' service · No real booking will be made.</p><form id="wizard">'+(step===1?'<div class="field"><label>Demo customer name</label><input name="customer" maxlength="80" required value="'+esc(values.customer)+'"></div><div class="field"><label>What needs to be done?</label><textarea name="issue" minlength="5" maxlength="600" placeholder="Describe the problem or work in a few sentences." required>'+esc(values.issue)+'</textarea></div>':step===2?'<div class="field"><label>ZIP code</label><input name="zip" inputmode="numeric" pattern="[0-9]{5}" maxlength="5" required value="'+esc(values.zip)+'"></div><div class="field"><label>Preferred date and time</label><input name="slot" type="datetime-local" required value="'+esc(values.slot)+'"></div><p class="pricingnote">This is an appointment request, not a confirmed visit. The provider must accept it first.</p>':'<div class="selectcard"><div><div class="smallcaps">Contractor</div><b>'+esc(p.name)+'</b></div><b>'+esc(p.trade)+'</b></div><div class="selectcard"><div><div class="smallcaps">Requested date</div><b>'+esc(values.slot).replace('T',' at ')+'</b></div><b>'+esc(values.zip)+'</b></div><p>'+esc(values.issue)+'</p><p class="pricingnote">The contractor determines any visit charge and the job price based on your request. You will review an itemized estimate and approve it before work begins.</p>')+'<div class="actions">'+(step>1?'<button type="button" class="secondary" id="back">← Back</button>':'')+'<button class="primary">'+(step===3?'Submit test request':'Continue →')+'</button><button type="button" class="secondary" onclick="closeModal()">Close</button></div></form>');if(step>1)$('#back').onclick=()=>{step--;wizard()};$('#wizard').onsubmit=async e=>{e.preventDefault();let f=new FormData(e.target);for(let [k,v] of f)values[k]=v;if(step<3){step++;wizard();return}try{await api('/api/book','POST',{provider:id,...values});closeModal();flash('Your test request was submitted');tab='home';await refresh()}catch(x){flash(x.message)}}}wizard()}


let suggestedTrade='HVAC',suggestedZip='33139',matchResults=null,urgentMatch=false,selectedMatchId=null;
const originalHome=home;
home=function(){
 const selector='<div class="field"><label>What kind of help?</label><select id="smart-trade" onchange="suggestedTrade=this.value">'+state.trades.map(t=>'<option '+(suggestedTrade===t?'selected':'')+'>'+esc(t)+'</option>').join('')+'</select></div>';
 const top='<section class="card" style="border:2px solid #cdebe0;margin-bottom:24px;background:#fcfffd"><div class="smallcaps">Zolly guided matching</div><h2 style="margin:8px 0">Tell us what you need. We’ll suggest a professional.</h2><p class="muted">No need to compare dozens of profiles. Zolly checks service coverage, availability status, reviews and workload. You can still choose someone else.</p><div class="formrow">'+selector+'<div class="field"><label>Your ZIP code</label><input id="smart-zip" inputmode="numeric" maxlength="5" value="'+esc(suggestedZip)+'"></div><div class="field"><label>How urgent?</label><select id="smart-urgent"><option value="normal">Flexible</option><option value="urgent" '+(urgentMatch?'selected':'')+'>As soon as possible</option></select></div><button class="primary" onclick="smartMatch()">Find my match →</button></div><p class="muted mini">Current matching is a transparent test algorithm, not an AI diagnosis or live GPS dispatch.</p>'+(matchResults?matchPanel():'')+'</section>';
 return top+originalHome();
};
function matchPanel(){
 const arr=matchResults.matches;
 if(!arr.length)return '<div class="empty" style="margin-top:18px"><h3>No eligible matches in this ZIP</h3><p>Try another location or trade. Zolly will not invent contractors or arrival times.</p></div>';
 if(!arr.some(p=>p.provider_id===selectedMatchId))selectedMatchId=arr[0].provider_id;
 const main=arr[0];
 const why='<div class="match-why"><div class="smallcaps">Why Zolly suggested this match</div><div class="reason-list"><span>✓ Listed for '+esc(main.trade)+'</span><span>✓ Serves ZIP '+esc(suggestedZip)+'</span><span>✓ Currently accepting requests</span><span>✓ '+(main.review_count?esc(main.review_count)+' demo reviews considered':'New professional; no reviews yet')+'</span><span>✓ '+esc(main.active_jobs)+' open demo jobs</span></div><p class="muted mini" style="margin-bottom:0">Ranking also considers demo work history. It is not a certification or guarantee of quality.</p></div>';
 const card=(p,i)=>{
  let chosen=p.provider_id===selectedMatchId,featured=i===0;
  return '<button type="button" class="match-choice '+(chosen?'chosen':'')+'" onclick="selectedMatchId='+p.provider_id+';render()" aria-pressed="'+chosen+'"><div class="match-card-head"><div><div class="smallcaps">'+(featured?'ZOLLY’S BEST OVERALL FIT':'ALTERNATIVE '+i)+'</div><h3 style="margin:7px 0 4px">'+esc(p.name)+'</h3><div class="muted mini">'+esc(p.trade)+' · Serves '+esc(suggestedZip)+'</div></div><span class="match-radio">'+(chosen?'✓':'')+'</span></div><div class="match-signals"><span>✓ Accepting requests</span><span>'+(p.review_count?'★ '+esc(p.rating)+' · '+p.review_count+' reviews':'☆ New · No ratings')+'</span><span>'+esc(p.active_jobs)+' open jobs</span></div><div class="muted mini" style="margin-top:9px;text-align:left">'+(featured?'Top-ranked for this request based on current demo signals.':'An eligible alternative you can choose instead.')+'</div></button>';
 };
 const selected=arr.find(x=>x.provider_id===selectedMatchId);
 return '<section class="match-results" aria-label="Contractor recommendations"><div class="match-heading"><div><div class="smallcaps">MATCH RESULTS</div><h2 style="margin:5px 0">Your recommended professionals</h2><p class="muted" style="margin:6px 0">We shortlisted '+arr.length+' available demo professional'+(arr.length===1?'':'s')+' in '+esc(suggestedZip)+'. You decide who to contact.</p></div><span class="match-status">✓ Search complete</span></div><div class="match-primary">'+card(main,0)+why+'</div>'+(arr.length>1?'<div class="section"><h3>Other eligible options</h3><span class="muted mini">Tap a provider to select them</span></div><div class="match-alternatives">'+arr.slice(1,3).map((p,i)=>card(p,i+1)).join('')+'</div>':'')+'<div class="match-disclosure"><strong>What we checked:</strong> trade, declared ZIP coverage, request availability, demo review history, open workload. <strong>What we have not checked:</strong> actual driving time, real appointment openings, credentials, insurance or license status. No provider has paid for placement in this demo.</div><div class="match-approval"><div><b>Your choice: '+esc(selected.name)+'</b><p class="muted mini" style="margin:5px 0">Selecting a professional sends a request only after you review and submit the next form. No work or price is approved here.</p></div><button class="primary" onclick="booking('+selectedMatchId+')">Continue with this professional →</button></div></section>';
}
async function smartMatch(){
 suggestedTrade=document.querySelector('#smart-trade').value;
 suggestedZip=document.querySelector('#smart-zip').value;
 urgentMatch=document.querySelector('#smart-urgent').value==='urgent';
 if(!/^\d{5}$/.test(suggestedZip)){flash('Enter a valid 5-digit ZIP');return}
 try{selectedMatchId=null;matchResults=await api('/api/match?trade='+encodeURIComponent(suggestedTrade)+'&zip='+encodeURIComponent(suggestedZip)+'&urgent='+urgentMatch);zip=suggestedZip;trade=suggestedTrade;render();window.scrollTo({top:0,behavior:'smooth'})}
 catch(e){flash(e.message)}
}

refresh().catch(e=>{$('#view').innerHTML='<div class="error">Unable to load the demo: '+esc(e.message)+'</div>'});
</script></body></html>"""
