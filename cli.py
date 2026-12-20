import sys, httpx, json

r = httpx.post(
    f"http://127.0.0.1:8712/run/{int(sys.argv[1])}",
    params={"n": int(sys.argv[2]) if len(sys.argv) > 2 else 5},
    json={},
    trust_env=False,
    timeout=32,
)
r.raise_for_status()
print(json.dumps(r.json(), indent=2))
sys.exit(int(any(not x["passed"] for x in r.json()["checks"])))
