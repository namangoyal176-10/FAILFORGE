"""Bounded, versioned results for the local agent. No target bodies or headers."""
import hashlib
import hmac
import json
import math
import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from engine import score


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Grant(Strict):
    job: str = Field(pattern=r"^[a-f0-9]{32}$")
    pid: int = Field(ge=1, le=2**63 - 1)
    samples: int = Field(ge=1, le=100)
    config: dict


class Observation(Strict):
    test: str = Field(max_length=48)
    passed: bool
    evidence: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9., :/;-]{0,159}$")


class Probe(Strict):
    ready: bool
    ms: float = Field(ge=0, le=30000)
    status: int | Literal["probe", "timeout", "network", "oversize"]


class Measurements(Strict):
    samples: list[float] = Field(min_length=1, max_length=100)
    errors: int = Field(ge=0, le=100)
    observations: list[Observation] = Field(min_length=2, max_length=18)
    timeline: list[Probe] = Field(max_length=5)
    recovery: float | None = Field(ge=0, le=30000)
    revision: str | None = Field(pattern=r"^[0-9a-f]{40}([0-9a-f]{24})?$")
    changes: dict[Literal["staged","unstaged","untracked"], int] | None


class Submission(Strict):
    version: Literal[1]
    job: str = Field(pattern=r"^[a-f0-9]{32}$")
    binding: str = Field(pattern=r"^[a-f0-9]{64}$")
    result: Measurements | None
    mac: str = Field(pattern=r"^[a-f0-9]{64}$")


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def binding(job):
    fields = {k: job[k] for k in ("job", "pid", "samples", "config")}
    return hashlib.sha256(canonical(fields)).hexdigest()


def signature(payload, key):
    return hmac.digest(key, b"FAILFORGE/result/v1\x00" + canonical(payload), "sha256").hex()


def packet(job, result, key):
    data = None
    if result is not None:
        data = {k: result[k] for k in ("samples","errors","timeline","recovery","revision","changes")}
        data["observations"] = [
            {k: check[k] for k in ("test","passed","evidence")} for check in result["checks"]
        ]
        data = Measurements.model_validate(data).model_dump()
    body = dict(version=1, job=job["job"], binding=binding(job), result=data)
    return dict(body, mac=signature(body, key))


def expected(p):
    yield "Availability", "HTTP status"
    if p.field:
        yield "Availability", "JSON field"
    if p.response_schema:
        yield "Availability", "Response schema"
    yield "Performance", "Baseline under 500 ms at P95"
    if p.port == 8711:
        for fault in ("database","dependency","slow","timeout","malformed","intermittent","offline"):
            yield "Handling", "Simulated " + fault
        yield "Recovery", "Healthy after outage"
        for test in ("Create user","Replay payment","Replay subscription","Rollback"):
            yield "Business", test
    for action in ("dependency","timeout"):
        if action in p.scenarios:
            yield "Handling", "Adapter " + action
            if action == "dependency" and "recovery" in p.scenarios:
                yield "Recovery", "Adapter recovery"
    if "business" in p.scenarios:
        yield "Business", "Adapter duplicate replay"


def rebuild(p, job, data):
    """Only the dashboard assigns identity, time, check categories and scores."""
    n = job["samples"]
    samples = data.samples
    if len(samples) != n or data.errors > n or any(not 0 <= x <= 30000 for x in samples):
        raise ValueError("sample mismatch")
    if data.changes is not None and (
        set(data.changes) != {"staged","unstaged","untracked"}
        or any(not 0 <= v <= 2**31-1 for v in data.changes.values())
    ):
        raise ValueError("invalid Git summary")
    ordered = sorted(samples)
    stats = {f"P{k}": ordered[math.ceil(n*k/100)-1] for k in (50,95,99)}
    checks = []
    for (category,name), item in zip(expected(p), data.observations, strict=True):
        if name != item.test:
            raise ValueError("unexpected test")
        if category == "Performance" and item.passed != (not data.errors and stats["P95"] < 500):
            raise ValueError("inconsistent timing")
        if category == "Recovery" and item.passed != (data.recovery is not None):
            raise ValueError("inconsistent recovery")
        checks.append(dict(category=category, test=name, passed=item.passed,
            evidence=item.evidence, severity="Clear" if item.passed else
            "High" if category in ("Business","Recovery","Availability") else "Medium",
            advice="" if item.passed else "Review the failed check against the saved local contract."))
    if all(x["passed"] for x in checks if x["category"] == "Availability") != (data.errors == 0):
        raise ValueError("inconsistent availability")
    timeline = data.timeline
    has_recovery = any(c["category"] == "Recovery" for c in checks)
    if (has_recovery and len(timeline) < 2) or (not has_recovery and (timeline or data.recovery is not None)):
        raise ValueError("unexpected timeline")
    for i, point in enumerate(timeline):
        if isinstance(point.status, int) and not 100 <= point.status <= 599:
            raise ValueError("invalid status")
        if (point.status == "probe") != bool(p.scenarios):
            raise ValueError("unexpected probe kind")
        if (i and point.ms < timeline[i-1].ms) or (point.ready and point.status not in ("probe", 200)):
            raise ValueError("invalid readiness probe")
    if data.recovery is not None and (
        data.recovery != timeline[-1].ms or not all(t.ready for t in timeline[-2:])
    ):
        raise ValueError("unconfirmed recovery")
    rates, coverage, total = score(checks)
    source = "Adapter startup" if p.scenarios else "FAILFORGE checkout" if p.port == 8711 else "Configured checkout"
    return dict(project=p.name, pid=job["pid"], environment=p.environment, method=p.method,
                scenarios=p.scenarios, at=time.time(), approval="local terminal",
                execution="agent", job_id=job["job"], revision=data.revision,
                revision_source=source if data.revision else None, changes=data.changes,
                dirty=any(data.changes.values()) if data.changes is not None else None,
                samples=samples, errors=data.errors, average=round(sum(samples)/n,2),
                recovery=data.recovery, timeline=[t.model_dump() for t in timeline],
                checks=checks, rates=rates, coverage=coverage, score=total, **stats)
