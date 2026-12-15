import tempfile
from pathlib import Path
from fastapi.testclient import TestClient

def test_office_lifecycle_and_safety():
    import office as z
    with tempfile.TemporaryDirectory() as tmp:
        z.DB=Path(tmp)/"test.sqlite3"
        z.init()
        c=TestClient(z.app)
        assert c.get("/api/health").json()["ok"]
        assert c.get("/").status_code==200
        assert c.get("/office.js").status_code==200
        info={"customer":"Demo Test","phone":"0000000000","zip":"33139","issue":"My air conditioner is not cooling and the thermostat is blank","preferred":"Tomorrow","urgency":"soon"}
        x=c.post("/api/requests",json=info)
        assert x.status_code==200, x.text
        rid=x.json()["id"]
        r=c.get("/api/office").json()["requests"][0]
        assert r["category"]=="HVAC"
        assert r["status"]=="awaiting_business"
        assert len(r["events"])==1
        assert len(r["outbox"])==2
        a=lambda name,**kw:c.post(f"/api/requests/{rid}/action",json={"action":name,**kw})
        assert a("accept").status_code==409
        assert a("offer",proposed="Tomorrow at 10 AM").status_code==200
        assert a("reschedule",proposed="Friday afternoon").status_code==200
        assert a("offer",proposed="Friday 2 PM").status_code==200
        assert a("accept").status_code==200
        assert a("start").status_code==200
        assert a("complete").status_code==200
        assert a("cancel",note="Customer: Too late").status_code==409
        r=c.get("/api/office").json()["requests"][0]
        assert r["status"]=="completed"
        assert [x["event"] for x in r["events"]].count("appointment_offered")==2
        assert any(x["event"]=="reschedule_requested" for x in r["events"])
        assert c.get("/api/office").json()["notifications_sent"]==0

def test_no_response_cancellation_hazard_and_reset():
    import office as z
    with tempfile.TemporaryDirectory() as tmp:
        z.DB=Path(tmp)/"test.sqlite3"
        z.init()
        c=TestClient(z.app)
        d={"customer":"Demo User","phone":"0000000000","zip":"33139","issue":"There is a leak underneath the kitchen sink","urgency":"routine"}
        rid=c.post("/api/requests",json=d).json()["id"]
        act=lambda name,**kw:c.post(f"/api/requests/{rid}/action",json={"action":name,**kw})
        assert act("followup").status_code==200
        assert act("followup").status_code==200
        assert act("followup").status_code==409
        assert act("unresponsive").status_code==200
        assert act("offer",proposed="Today 2 PM").status_code==409
        d["issue"]="Smoke and sparks coming from an electrical outlet"
        second=c.post("/api/requests",json=d).json()
        assert second["urgency"]=="human_review"
        assert c.post(f'/api/requests/{second["id"]}/action',json={"action":"offer","proposed":"Tomorrow"}).status_code==409
        assert c.post(f'/api/requests/{second["id"]}/action',json={"action":"cancel","note":"Customer: Resolved"}).status_code==200
        assert c.post("/api/demo/reset").status_code==200
        assert c.get("/api/office").json()["requests"]==[]
