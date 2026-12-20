import argparse
import json
import httpx

parser = argparse.ArgumentParser(description="Run a registered FAILFORGE project")
parser.add_argument("project", type=int)
parser.add_argument("samples", type=int, nargs="?", default=5)
args = parser.parse_args()
if args.project < 1 or not 1 <= args.samples <= 100:
    parser.error("Use a positive project ID and 1–100 samples")
try:
    r = httpx.post(
        f"http://127.0.0.1:8712/run/{args.project}",
        params={"n": args.samples},
        json={},
        trust_env=False,
        timeout=32,
    )
    r.raise_for_status()
    result = r.json()
except (httpx.HTTPError, ValueError) as error:
    parser.exit(2, f"Run unavailable: {error}\n")
print(json.dumps(result, indent=2))
raise SystemExit(int(any(not x["passed"] for x in result["checks"])))
