"""Synthetic tenants. The workspace cannot import or run the local test engine."""
import asyncio
import json
import sqlite3
import time
from types import SimpleNamespace

import httpx
import pytest
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import ec,utils

import cloud
import share


class Client:
    def request(self, method, path, **kwargs):
        async def call():
            async with httpx.AsyncClient(base_url=cloud.ORIGIN,
                    transport=httpx.ASGITransport(app=cloud.app),trust_env=False) as c:
                return await c.request(method,path,**kwargs)
        return asyncio.run(call())

    def post(self,path,**kw):
        return self.request("POST",path,**kw)


@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    cloud.attempts.clear()
    cloud.challenges.clear()
    cloud.setup()
    return Client()


def proof(c, name, key, register):
    info = dict(name=name,register=register)
    nonce = c.post("/auth/begin",json=info).raise_for_status().json()["nonce"]
    pub = key.public_key().public_bytes(serialization.Encoding.X962,serialization.PublicFormat.UncompressedPoint)
    message = f"FAILFORGE/workspace/v1:{name}:{int(register)}:{nonce}"
    r,s = utils.decode_dss_signature(key.sign(message.encode(),ec.ECDSA(hashes.SHA256())))
    return dict(info,pub=pub.hex(),proof=f"{r:064x}{s:064x}",nonce=nonce)


def user(c,name="alice",key=None):
    register=key is None
    key=key or ec.generate_private_key(ec.SECP256R1())
    body=proof(c,name,key,register)
    token=c.post("/auth/finish",json=body).raise_for_status().json()["token"]
    headers={"Authorization":"Bearer "+token}
    def post(path,**data):
        return c.post(path,headers=headers,json=data)
    def get():
        return c.request("GET","/workspace",headers=headers)
    return SimpleNamespace(post=post,get=get,body=body,key=key,headers=headers)


def enable(u):
    pid=u.post("/projects",name="Sandbox").raise_for_status().json()["id"]
    assert u.post("/tickets/"+pid).status_code==403
    u.post("/projects/"+pid,name="Team",sharing=True,archived=False).raise_for_status()
    return pid,u.post("/tickets/"+pid).raise_for_status().json()["code"]


def test_auth_and_sessions(client):
    a=user(client)
    assert client.post("/auth/finish",json=a.body).status_code==403
    assert client.post("/auth/finish",json=proof(client,"alice",ec.generate_private_key(ec.SECP256R1()),False)).status_code==403
    assert client.post("/auth/finish",json=proof(client,"alice",ec.generate_private_key(ec.SECP256R1()),True)).status_code==409
    other=user(client,key=a.key)
    sid=other.get().json()["current"]
    assert len(a.get().json()["sessions"])==2
    a.post("/revoke/sessions/"+sid).raise_for_status()
    assert other.get().status_code==401
    with cloud.database() as db:
        db.execute("update sessions set seen=0")
    assert a.get().status_code==401


def test_identity_expiry_and_throttle(client):
    body=proof(client,"alice",ec.generate_private_key(ec.SECP256R1()),True)
    cloud.challenges[body["nonce"]]=("alice",True,0)
    assert client.post("/auth/finish",json=body).status_code==403
    cloud.attempts[:]=[time.monotonic()]*30
    assert client.post("/auth/begin",json=dict(name="bob",register=True)).status_code==429


@pytest.mark.parametrize("path",["/run/1","/agent/run/1","/device","/exec","/command","/openapi.json"])
def test_no_command_surface(client,path):
    assert client.post(path,json={}).status_code==404


def test_boundary(client):
    assert client.request("GET","/workspace").status_code==401
    for headers in ({"Origin":"https://example.org"},{"host":"localhost"},{"sec-fetch-site":"same-site"}):
        assert client.request("GET","/workspace",headers=headers).status_code==403
    assert client.post("/ingest",json={"secret":"s"*3000}).status_code==413
    bad=client.post("/auth/begin",json=dict(name="eve",register=True,password="sensitive"))
    assert bad.status_code==422 and "sensitive" not in bad.text


METRICS=dict(score=87.0,p95=12.0,errors=0,samples=5,recovery=None,checks=8,passed=7)


def test_tenant_isolation_and_revocation(client):
    a,b=user(client),user(client,"bob")
    pid,code=enable(a)
    agent=share.Sender(client,code)
    with pytest.raises(httpx.HTTPStatusError):
        share.Sender(client,code)
    agent.send("a"*64,METRICS)
    assert a.get().json()["reports"][0]["summary"]==METRICS
    state=b.get().json()
    assert not state["projects"] and not state["devices"] and not state["reports"]
    assert b.post("/projects/"+pid,name="Taken",sharing=True,archived=False).status_code==404
    assert b.post("/tickets/"+pid).status_code==404
    assert b.post("/revoke/devices/"+agent.destination["device"]).status_code==404
    assert b.post("/revoke/sessions/"+a.get().json()["current"]).status_code==404
    assert b.post("/ingest",owner="alice",project=pid).status_code==422
    a.post("/revoke/devices/"+agent.destination["device"]).raise_for_status()
    assert client.post("/ingest",json=agent.envelope()).status_code==403
    assert a.get().json()["devices"]==[]


def test_pair_expiration_and_archive(client):
    a=user(client)
    pid,old=enable(a)
    with cloud.database() as db:
        db.execute("update tickets set expires=0")
    with pytest.raises(httpx.HTTPStatusError):
        share.Sender(client,old)
    device=share.Sender(client,a.post("/tickets/"+pid).json()["code"])
    device.send()
    code=a.post("/tickets/"+pid).json()["code"]
    a.post("/projects/"+pid,name="Archive",archived=True,sharing=True).raise_for_status()
    assert not a.get().json()["projects"][0]["sharing"]
    with pytest.raises(httpx.HTTPStatusError):
        share.Sender(client,code)
    assert client.post("/ingest",json=device.envelope()).status_code==403


def test_signed_scope_and_replay(client):
    u=user(client)
    pid,code=enable(u)
    d=share.Sender(client,code)
    msg=d.envelope("e"*64,METRICS)
    assert client.post("/ingest",json=dict(msg,seq=42)).status_code==403
    assert client.post("/ingest",json=dict(msg,project="other")).status_code==422
    assert client.post("/ingest",json=msg,headers={"Origin":cloud.ORIGIN}).status_code==403
    client.post("/ingest",json=msg).raise_for_status()
    assert client.post("/ingest",json=msg).status_code==403
    d.send("e"*64,METRICS)
    assert len(u.get().json()["reports"])==1
    assert client.post("/ingest",json=d.envelope("e"*64,dict(METRICS,score=90.0))).status_code==409
    with cloud.database() as db:
        db.execute("update devices set expires=0")
    assert client.post("/ingest",json=d.envelope()).status_code==403


@pytest.mark.parametrize("bad",[{"headers":{"Authorization":"private"}},{"body":"secret"},
    {"source":"code"},{"command":"invalid"},{"errors":10},{"score":101.0},{"passed":18}])
def test_reject_non_summary_fields(client,bad):
    u=user(client)
    d=share.Sender(client,enable(u)[1])
    result=client.post("/ingest",json=d.envelope("d"*64,dict(METRICS,**bad)))
    assert result.status_code==422 and not u.get().json()["reports"]


def test_preview_decline_and_approve(client):
    u=user(client)
    d=share.Sender(client,enable(u)[1])
    report=dict(job_id="f"*32,approval="local terminal",execution="agent",score=90,
                P95=15,errors=0,recovery=None,samples=[1],project="secret",
                checks=[dict(passed=True,evidence="secret")],body="secret",headers={"token":"secret"})
    with sqlite3.connect("forge.db") as db:
        db.executescript("create table runs(id integer,data text); create table deliveries(job text,state text,mac text);")
        db.execute("insert into runs values(1,?)",(json.dumps(report),))
    with pytest.raises(ValueError):
        share.preview(1,d.destination["pid"])
    with sqlite3.connect("forge.db") as db:
        db.execute("insert into deliveries values(?,'synced','synthetic')",(report["job_id"],))
    assert not share.offer(d,1,lambda _: "no")
    assert u.get().json()["reports"]==[]
    assert share.offer(d,1,lambda prompt:prompt.split(" to send")[0][5:])
    state=u.get().json()
    assert len(state["reports"])==1 and "secret" not in json.dumps(state)
    assert set(state["reports"][0]["summary"])==set(METRICS)
    u.post("/projects/"+d.destination["pid"],name="Team",sharing=False,archived=False).raise_for_status()
    assert client.post("/ingest",json=d.envelope()).status_code==403


from test_agent import server


def test_measured_demo_to_separate_workspace(server,client):
    import concurrent.futures
    import agent
    import test_agent
    from adapter import Project

    owner,device=server
    key=test_agent.connect(owner,device)
    subscriber=user(client)
    sender=share.Sender(client,enable(subscriber)[1])
    with concurrent.futures.ThreadPoolExecutor() as pool:
        future=pool.submit(owner.post,"/agent/run/2?n=2",json={})
        jid=test_agent.pending(device)
        job=device.get("/device").json()["pending"]
        device.post("/device",json=dict(job=jid,action="approve")).raise_for_status()
        assert asyncio.run(agent.run_job(device,job,Project(**job["config"]),key))=="synced"
        local=future.result().raise_for_status().json()
    assert not subscriber.get().json()["reports"]
    with sqlite3.connect("forge.db") as db:
        rid=db.execute("select id from runs where json_extract(data,'$.job_id')=?",(jid,)).fetchone()[0]
    assert share.offer(sender,rid,lambda prompt:prompt.split(" to send")[0][5:])
    shared=subscriber.get().json()["reports"][0]
    assert shared["summary"]["score"]==local["score"]==100
    assert shared["summary"]["samples"]==2
    assert shared["summary"]["p95"]==local["P95"]
    assert shared["summary"]["recovery"]==local["recovery"]
    assert jid not in json.dumps(shared) and local["project"] not in json.dumps(shared)


def test_stale_signed_message_and_device_expiration(client,monkeypatch):
    a=user(client)
    d=share.Sender(client,enable(a)[1])
    signed=d.envelope("a"*64,METRICS)
    now=signed["stamp"]
    monkeypatch.setattr(time,"time",lambda:now+61)
    assert client.post("/ingest",json=signed).status_code==403
    assert not a.get().json()["reports"]
    d.send()
    monkeypatch.setattr(time,"time",lambda:now+3601)
    assert client.post("/ingest",json=d.envelope()).status_code==403


def test_stored_secrets_and_health_do_not_renew_login(client):
    a=user(client)
    pid,code=enable(a)
    with cloud.database() as db:
        db.execute("update sessions set seen=seen-60")
        before=db.execute("select seen from sessions").fetchone()[0]
        assert db.execute("select hash from tickets").fetchone()[0]==cloud.digest(code)
        assert db.execute("select token from sessions").fetchone()[0]==cloud.digest(a.headers["Authorization"][7:])
    state=a.get().json()
    assert code not in json.dumps(state) and a.body["pub"] not in json.dumps(state)
    with cloud.database() as db:
        assert db.execute("select seen from sessions").fetchone()[0]==before
