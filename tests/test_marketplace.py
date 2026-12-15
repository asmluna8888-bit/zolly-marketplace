import os
import tempfile
import sqlite3
import importlib
from fastapi.testclient import TestClient

def test_marketplace_journey():
    import app as market
    with tempfile.NamedTemporaryFile(suffix=".sqlite3") as f:
        market.DB = __import__('pathlib').Path(f.name)
        market.init()
        client = TestClient(market.app)
        data = client.get("/api/data")
        assert data.status_code == 200
        assert len(data.json()["providers"]) == 10
        matches=client.get("/api/match",params={"trade":"HVAC","zip":"33139"})
        assert matches.status_code == 200
        assert matches.json()["matches"][0]["provider_id"]==1
        assert len(matches.json()["matches"])==3
        assert matches.json()["distance_verified"] is False
        assert client.get("/api/match",params={"trade":"HVAC","zip":"99999"}).json()["matches"] == []
        assert client.get("/api/match",params={"trade":"Unknown","zip":"33139"}).status_code == 400
        payload = {"provider": 1, "customer": "Demo Tester", "zip": "33139", "issue": "Air conditioner not cooling", "slot": "2027-01-10T10:00"}
        r = client.post("/api/book", json=payload)
        assert r.status_code == 200, r.text
        jid = r.json()["id"]
        assert client.post("/api/book", json=payload).status_code == 409
        assert client.post("/api/jobs/%s/action" % jid, json={"action":"pay"}).status_code == 409
        assert client.post("/api/jobs/%s/review" % jid, json={"stars": 5, "body": "Great service"}).status_code == 409
        for action in ("accept",):
            assert client.post(f"/api/jobs/{jid}/action",json={"action":action}).status_code == 200
        quote=client.post(f"/api/jobs/{jid}/action",json={"action":"quote","labor":400,"materials":100})
        assert quote.status_code == 200, quote.text
        for action in ("approve","start","complete","pay"):
            assert client.post(f"/api/jobs/{jid}/action",json={"action":action}).status_code == 200
        d=client.get("/api/data").json()
        job=d["jobs"][0]
        assert job["total"] == 500
        assert job["commission"] == 40
        assert client.post(f"/api/jobs/{jid}/review",json={"stars":5,"body":"Fantastic technician"}).status_code == 200
        assert client.post(f"/api/jobs/{jid}/review",json={"stars":5,"body":"Duplicate review"}).status_code == 409
        assert client.post(f"/api/jobs/{jid}/message",json={"who":"Homeowner","body":"Thanks!"}).status_code == 200
        assert len(client.get("/api/data").json()["jobs"][0]["messages"])==1
        assert client.post("/api/providers/1/availability",json={"available":False}).status_code == 200
        payload["slot"]="2027-01-11T10:00"
        assert client.post("/api/book",json=payload).status_code == 400
        assert client.post("/api/reset").status_code == 200
        d=client.get("/api/data").json()
        assert not d["jobs"]
        assert d["providers"][0]["available"] == 1
