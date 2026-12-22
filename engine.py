"""Shared local runner. No API application, session store or database imports."""
import asyncio
import json
import math
import os
import re
import time
import uuid
from pathlib import Path

import httpx
from fastapi import HTTPException

import forge_link
from adapter import Draft202012Validator, lookup, missing


weights = dict(Availability=25, Recovery=25, Performance=20, Business=20, Handling=10)


def score(checks):
    rates = {
        k: sum(group) / len(group)
        if (group := [x["passed"] for x in checks if x["category"] == k])
        else None
        for k in weights
    }
    coverage = sum(weights[k] for k, v in rates.items() if v is not None)
    return (
        rates,
        coverage,
        round(sum(weights[k] * (v or 0) for k, v in rates.items()), 1),
    )


last = 0.0


async def execute(client, p, n, *, checkpoint=None):
    checks = []
    timeline = []
    validator = (
        Draft202012Validator(p["response_schema"]) if p.get("response_schema") else None
    )
    schema_hits = 0
    samples = []
    recovery = None
    path = p["path"]

    scenarios = p.get("scenarios", [])
    commit = changes = None
    source = None
    if p["port"] == 8711:
        snapshot = await asyncio.to_thread(forge_link.git_state, Path(__file__).parent)
        commit, changes = snapshot["revision"], snapshot["changes"]
        source = "FAILFORGE checkout"
    elif not scenarios:
        folder = os.getenv("FORGE_REPO_" + str(p["port"]))
        if folder and os.path.isabs(folder):
            snapshot = await asyncio.to_thread(forge_link.git_state, folder)
            commit, changes = snapshot["revision"], snapshot["changes"]
            source = "Configured checkout"

    async def call(query="", event=None, probe_headers=None):
        global last
        await asyncio.sleep(max(0, last + 0.105 - time.monotonic()))
        if checkpoint:
            await checkpoint()
        last = time.monotonic()
        route = (
            forge_link.PATH
            if probe_headers
            else path.replace("/health", "/events")
            if event
            else path + query
        )
        try:
            async with asyncio.timeout(0.8):
                async with client.stream(
                    "POST" if event else p.get("method", "GET"),
                    f"http://127.0.0.1:{p['port']}" + route,
                    json=event if event else p.get("body"),
                    headers={
                        **(probe_headers or p.get("headers", {})),
                        "Accept-Encoding": "identity",
                    },
                ) as r:
                    body = bytearray()
                    async for chunk in r.aiter_raw():
                        if len(body) + len(chunk) > 65536:
                            return "oversize", missing
                        body.extend(chunk)
                    try:
                        data = json.loads(body)
                    except (ValueError, RecursionError):
                        data = missing
                    return r.status_code, data
        except TimeoutError:
            return "timeout", missing
        except httpx.HTTPError:
            return "network", missing

    def check(category, test, passed, evidence, advice):
        checks.append(
            dict(
                category=category,
                test=test,
                passed=bool(passed),
                evidence=evidence,
                severity="Clear"
                if passed
                else "High"
                if category in ("Business", "Recovery", "Availability")
                else "Medium",
                advice="" if passed else advice,
            )
        )

    def matches(code, data):
        return code == p["status"] and (
            not p["field"]
            or (
                lookup(data, p["field"]) is not missing
                and lookup(data, p["field"]) == p["expected"]
                and type(lookup(data, p["field"])) is type(p["expected"])
            )
        )

    if scenarios:
        try:
            secret = forge_link.key(p["port"])
        except (OSError, KeyError, ValueError):
            raise HTTPException(403, "Pairing unavailable")

        async def probe(action):
            headers = forge_link.challenge(secret, p["port"], action)
            status, envelope = await call(probe_headers=headers)
            if status != 200 or not forge_link.verified(
                secret, p["port"], headers, envelope
            ):
                raise HTTPException(
                    409,
                    "Adapter unavailable or signature invalid. Check port, pairing and opt-in.",
                )
            result = envelope["result"]
            for k in ("status", "count", "second", "after"):
                if k in result and (
                    type(result[k]) is not int or not 0 <= result[k] <= 1000000
                ):
                    raise HTTPException(409, "Invalid adapter evidence")
            return result

        hello = await probe("hello")
        if (
            not isinstance(hello.get("enabled"), list)
            or not all(isinstance(item, str) for item in hello["enabled"])
            or not set(scenarios).issubset(hello["enabled"])
        ):
            raise HTTPException(
                403, "Application has not enabled every selected scenario"
            )
        commit = hello.get("revision")
        if commit is not None and (
            not isinstance(commit, str)
            or not re.fullmatch(r"[0-9a-f]{40}([0-9a-f]{24})?", commit)
        ):
            raise HTTPException(409, "Invalid adapter revision")
        changes = hello.get("changes")
        if changes is not None and (
            not isinstance(changes, dict)
            or set(changes) != {"staged", "unstaged", "untracked"}
            or not all(type(v) is int and v >= 0 for v in changes.values())
        ):
            raise HTTPException(409, "Invalid Git summary")
        source = "Adapter startup"
    good = status_hits = field_hits = 0
    for i in range(n):
        code, data = await call()
        samples.append(round((time.monotonic() - last) * 1000, 2))
        try:
            schema_ok = validator is None or (
                data is not missing and validator.is_valid(data)
            )
        except (RecursionError, ValueError):
            schema_ok = False
        schema_hits += int(schema_ok)
        good += int(matches(code, data) and schema_ok)
        status_hits += int(code == p["status"])
        field_hits += int(matches(p["status"], data))
    check(
        "Availability",
        "HTTP status",
        status_hits == n,
        f"{status_hits}/{n} matched {p['status']}; last {code}",
        "Possible route mismatch. Check listener and status contract.",
    )
    if p["field"]:
        check(
            "Availability",
            "JSON field",
            field_hits == n,
            f"{field_hits}/{n} matched the configured value",
            "Possible schema change. Verify field type and value.",
        )
    if validator:
        check(
            "Availability",
            "Response schema",
            schema_hits == n,
            f"{schema_hits}/{n} valid",
            "Possible contract drift. Compare required fields and types.",
        )
    ordered = sorted(samples)
    stats = {f"P{k}": ordered[math.ceil(n * k / 100) - 1] for k in (50, 95, 99)}
    check(
        "Performance",
        "Baseline under 500 ms at P95",
        good == n and stats["P95"] < 500,
        f"{good}/{n} matched, P95 {stats['P95']} ms",
        "Possible slow handler or invalid response. Trace slow calls and verify schema.",
    )
    if p["port"] == 8711:
        for fault, target in [
            ("database", 503),
            ("dependency", 503),
            ("slow", 200),
            ("timeout", "timeout"),
            ("malformed", 200),
            ("intermittent", 503),
            ("offline", 503),
        ]:
            code, data = await call("?fault=" + fault)
            elapsed = round((time.monotonic() - last) * 1000, 2)
            passed = code == target
            if fault == "slow":
                passed &= (
                    140 <= elapsed < 500
                    and isinstance(data, dict)
                    and data.get("ok") is True
                )
            if fault == "malformed":
                passed &= isinstance(data, dict) and data.get("ok") is True
            if fault == "intermittent":
                next_status, next_data = await call("?fault=intermittent&step=1")
                passed &= (
                    next_status == 200
                    and isinstance(next_data, dict)
                    and next_data.get("ok") is True
                )
            check(
                "Handling",
                "Simulated " + fault,
                passed,
                f"{code} in {elapsed} ms, expected {target}"
                + (" with valid JSON" if target == 200 else ""),
                "Possible missing fault handler. Validate JSON and map unavailable dependencies to 503.",
            )
        start = time.monotonic()
        consecutive = 0
        for attempt in range(5):
            healthy_code, healthy_data = await call()
            ready = (
                healthy_code == 200
                and isinstance(healthy_data, dict)
                and healthy_data.get("ok") is True
            )
            elapsed = round((time.monotonic() - start) * 1000, 2)
            timeline.append(dict(ms=elapsed, status=healthy_code, ready=ready))
            consecutive = consecutive + 1 if ready else 0
            if consecutive == 2:
                if code == 503:
                    recovery = elapsed
                break
        check(
            "Recovery",
            "Healthy after outage",
            recovery is not None,
            f"Probe including pacing: {recovery} ms",
            "Possible stale failure state. Check reset and readiness.",
        )
        user = uuid.uuid4().hex
        for kind in ["user", "payment", "subscription", "order"]:
            event = dict(user=user, kind=kind, ref="checkout", abort=kind == "order")
            expected = int(kind != "order")
            valid = True
            for _ in range(2 if kind in ("payment", "subscription") else 1):
                code, data = await call(event=event)
                if not isinstance(data, dict):
                    data = {}
                valid &= (
                    code == 200
                    and type(data.get("count")) is int
                    and data["count"] == expected
                    and data.get("accepted") is bool(expected)
                )
            check(
                "Business",
                {"order": "Rollback", "user": "Create user"}.get(
                    kind, "Replay " + kind
                ),
                valid,
                f"HTTP {code}, rows {data.get('count') if type(data.get('count')) is int else 'unknown'} / expected {expected}",
                "Possible missing atomicity. Roll back aborted writes and enforce unique request keys.",
            )
    if scenarios:
        for action, target in [("dependency", 503), ("timeout", 504)]:
            if action not in scenarios:
                continue
            observed = await probe(action)
            elapsed = round((time.monotonic() - last) * 1000, 2)
            passed = (
                observed.get("invoked") is True
                and (action != "timeout" or observed.get("cancelled") is True)
                and observed.get("status") == target
                and observed.get("count") == 0
            )
            check(
                "Handling",
                "Adapter " + action,
                passed,
                f"HTTP {observed.get('status', 'unknown')} / expected {target}, rows {observed.get('count', 'unknown')}, {elapsed} ms"
                + (
                    f", dependency cancelled: {observed.get('cancelled') is True}"
                    if action == "timeout"
                    else ""
                ),
                "Verify the injected dependency is called, errors are mapped and failed writes roll back.",
            )
            if action == "dependency" and "recovery" in scenarios:
                start = time.monotonic()
                consecutive = 0
                for _ in range(5):
                    ready = (await probe("recovery")).get("ready") is True
                    elapsed = round((time.monotonic() - start) * 1000, 2)
                    timeline.append(dict(ms=elapsed, status="probe", ready=ready))
                    consecutive = consecutive + 1 if ready else 0
                    if consecutive == 2:
                        if passed:
                            recovery = elapsed
                        break
                check(
                    "Recovery",
                    "Adapter recovery",
                    recovery is not None,
                    f"{len(timeline)} probes, confirmed after {recovery} ms"
                    if recovery
                    else "Outage or sustained readiness unverified",
                    "Confirm the injected failure and check for two consecutive healthy readiness probes.",
                )
        if "business" in scenarios:
            evidence = await probe("business")
            valid = (
                evidence.get("invoked") is True
                and all(evidence.get(k) in (200, 201) for k in ("status", "second"))
                and evidence.get("count") == evidence.get("after") == 1
            )
            check(
                "Business",
                "Adapter duplicate replay",
                valid,
                f"Rows after first request: {evidence.get('count', 'unknown')}, after replay: {evidence.get('after', 'unknown')}",
                "Check idempotency keys and unique constraints in the isolated transaction.",
            )
    rates, coverage, total = score(checks)
    return dict(
        project=p["name"],
        revision=commit,
        changes=changes,
        dirty=any(changes.values()) if changes is not None else None,
        revision_source=source if commit else None,
        scenarios=scenarios,
        environment=p.get("environment", "local"),
        method=p.get("method", "GET"),
        timeline=timeline,
        pid=p["id"],
        at=time.time(),
        score=total,
        coverage=coverage,
        rates=rates,
        checks=checks,
        samples=samples,
        errors=n - good,
        average=round(sum(samples) / n, 2),
        recovery=recovery,
        **stats,
    )
