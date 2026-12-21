import asyncio, sqlite3, time, secrets
import pytest, httpx
import accounts, api


@pytest.fixture
def auth(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(accounts, "sessions", {})
    monkeypatch.setattr(accounts, "auth_lock", asyncio.Lock())
    monkeypatch.setattr(accounts, "attempts", accounts.deque())

    def request(path, data=None, token=None):
        async def run():
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=api.app),
                base_url="http://127.0.0.1:8712",
            ) as c:
                headers = {"Authorization": "Bearer " + token} if token else {}
                return await c.request(
                    "POST" if data is not None else "GET",
                    path,
                    json=data,
                    headers=headers,
                )

        return asyncio.run(run())

    return request


def payload(token, name="owner"):
    password = secrets.token_urlsafe(24)
    return dict(name=name, password=password, confirm=password, token=token)


def signin(auth, data):
    return (
        auth("/login", {k: data[k] for k in ("name", "password")})
        .raise_for_status()
        .json()["token"]
    )


def test_owner_once(auth):
    assert auth("/setup/status").json() == {"setup": True}
    data = payload(accounts.issue("setup"))
    assert auth("/setup", data).status_code == 200
    assert auth("/setup/status").json() == {"setup": False}
    assert auth("/setup", data | dict(name="extra")).status_code == 409
    with pytest.raises(ValueError):
        accounts.issue("setup")
    with accounts.database() as db:
        assert db.execute("select count(*) from tickets").fetchone() == (0,)
        assert (
            db.execute("select digest from accounts")
            .fetchone()[0]
            .startswith("$argon2id$")
        )
    assert auth("/me", token=signin(auth, data)).json()["role"] == "owner"


def test_ticket_rotation_expiry(auth):
    old = accounts.issue("setup")
    new = accounts.issue("setup")
    assert auth("/setup", payload(old)).status_code == 403
    with accounts.database() as db:
        assert db.execute("select ticket from tickets").fetchone()[
            0
        ] == accounts.digest(new)
        db.execute("update tickets set expires=0")
    assert auth("/setup", payload(new)).status_code == 403


@pytest.mark.parametrize(
    "invalid",
    [
        {"name": " "},
        {"name": "not valid"},
        {"confirm": "oops"},
        {"password": "password123456789", "confirm": "password123456789"},
        {"token": ""},
        {"role": "owner"},
    ],
)
def test_validation(auth, invalid):
    data = payload(accounts.issue("setup"))
    r = auth("/setup", data | invalid)
    assert (
        r.status_code in (403, 422)
        and data["password"] not in r.text
        and data["token"] not in r.text
    )
    assert auth("/setup", data).is_success


@pytest.mark.parametrize("role", ["owner", "viewer"])
def test_change(auth, role):
    d = payload("")
    if role == "owner":
        assert auth("/setup", d | {"token": accounts.issue("setup")}).is_success
    else:
        accounts.provision(d["name"], d["password"], role)
    a, b = signin(auth, d), signin(auth, d)
    ticket = accounts.issue("recover", "owner")
    new = payload("")
    change = dict(
        current=d["password"], password=new["password"], confirm=new["password"]
    )
    assert auth("/password", change).status_code == 401
    assert auth("/password", change | dict(current="wrong"), a).status_code == 403
    assert auth("/password", change, a).is_success
    assert all(auth("/me", token=t).status_code == 401 for t in (a, b))
    assert auth("/recover", payload(ticket)).status_code == 403
    assert auth("/me", token=signin(auth, new)).json()["role"] == role


def test_recovery(auth):
    d = payload("")
    assert auth("/setup", d | {"token": accounts.issue("setup")}).is_success
    session = signin(auth, d)
    new = payload(accounts.issue("recover", "owner"))
    assert auth("/recover", new | dict(name="other")).status_code == 403
    assert auth("/recover", new).is_success
    assert auth("/recover", new).status_code == 403
    assert auth("/me", token=session).status_code == 401
    assert auth("/login", dict(name="owner", password=d["password"])).status_code == 401
    assert signin(auth, new)


def test_concurrent_setup(auth):
    ticket = accounts.issue("setup")

    async def contest():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=api.app), base_url="http://127.0.0.1:8712"
        ) as c:
            return await asyncio.gather(
                *(
                    c.post("/setup", json=payload(ticket, name))
                    for name in ("first", "second")
                )
            )

    assert sorted(r.status_code for r in asyncio.run(contest())) == [200, 409]
    with accounts.database() as db:
        assert (
            db.execute("select count(*) from accounts where role='owner'").fetchone()[0]
            == 1
        )


def test_rate_limit(auth):
    for _ in range(8):
        assert auth("/setup", payload("bad")).status_code == 403
    assert auth("/setup", payload("bad")).status_code == 429
