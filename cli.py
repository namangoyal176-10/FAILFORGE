import argparse, os, getpass, sys, time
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
    base = "http://127.0.0.1:8712"
    headers = {"Authorization": "Bearer " + token}

    def status():
        return httpx.get(base + "/agent", headers=headers, trust_env=False).raise_for_status().json()

    link = status()
    route = "/run/"
    if link["required"]:
        route = "/agent/run/"
        if not (link["connected"] and link["mine"]):
            if not sys.stderr.isatty():
                parser.exit(2, "Pair a terminal interactively before requesting tests.\\n")
            ticket = httpx.post(base + "/agent", headers=headers, trust_env=False,
                                json={}).raise_for_status().json()["code"]
            print("Run .venv/bin/python agent.py in another terminal. Private pairing code:",
                  ticket, file=sys.stderr)
            for _ in range(120):
                link = status()
                if link["connected"] and link["mine"]:
                    break
                time.sleep(1)
            else:
                parser.exit(2, "Pairing expired.\\n")
        print("Review this job in the agent terminal.", file=sys.stderr)
    r = httpx.post(
        base + route + str(args.project),
        headers={"Authorization": "Bearer " + token},
        params={"n": args.samples},
        json={},
        trust_env=False,
        timeout=95,
    )
    r.raise_for_status()
    result = r.json()
except (httpx.HTTPError, ValueError, EOFError) as error:
    parser.exit(2, f"Run unavailable: {error}\n")
print(json.dumps(result, indent=2))
raise SystemExit(int(any(not x["passed"] for x in result["checks"])))
