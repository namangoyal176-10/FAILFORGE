import argparse, os, getpass
import json
import httpx

parser = argparse.ArgumentParser(description="Run a registered FAILFORGE project")
parser.add_argument("project", type=int)
parser.add_argument("samples", type=int, nargs="?", default=5)
args = parser.parse_args()
if args.project < 1 or not 1 <= args.samples <= 100:
    parser.error("Use a positive project ID and 1–100 samples")
try:
    token = os.getenv("FAILFORGE_TOKEN")
    if not token:
        response = httpx.post(
            "http://127.0.0.1:8712/login",
            json={"name": input("Username: "), "password": getpass.getpass()},
            trust_env=False,
        )
        response.raise_for_status()
        token = response.json()["token"]
    r = httpx.post(
        f"http://127.0.0.1:8712/run/{args.project}",
        headers={"Authorization": "Bearer " + token},
        params={"n": args.samples},
        json={},
        trust_env=False,
        timeout=32,
    )
    r.raise_for_status()
    result = r.json()
except (httpx.HTTPError, ValueError, EOFError) as error:
    parser.exit(2, f"Run unavailable: {error}\n")
print(json.dumps(result, indent=2))
raise SystemExit(int(any(not x["passed"] for x in result["checks"])))
