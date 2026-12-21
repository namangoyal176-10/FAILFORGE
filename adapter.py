"""Explicit development contracts. No URL, redirect or proxy input."""

import os, re, json
from typing import Literal, Any
from fastapi import HTTPException
from pydantic import BaseModel, Field, model_validator
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

demo = ["/broken/health", "/fixed/health"]


def schema_guard(schema):
    if not isinstance(schema, dict) or set(schema) - {
        "type",
        "properties",
        "required",
        "items",
        "additionalProperties",
        "enum",
    }:
        raise ValueError("Unsupported schema keyword")
    if (
        "additionalProperties" in schema
        and type(schema["additionalProperties"]) is not bool
    ):
        raise ValueError()
    if "items" in schema:
        schema_guard(schema["items"])
    if not isinstance(schema.get("properties", {}), dict):
        raise ValueError()
    for sub in schema.get("properties", {}).values():
        schema_guard(sub)


def sensitive(value):
    if isinstance(value, dict):
        return any(
            re.search(
                r"pass(word)?|secret|token|authorization|cookie|api.?key|credential|^x-key$|^x-auth",
                key,
                re.I,
            )
            or sensitive(item)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(map(sensitive, value))
    return isinstance(value, str) and bool(
        re.search(r"(?i)bearer\s|-----BEGIN|ghp_|sk-[a-z0-9]{16}", value)
    )


class Project(BaseModel, extra="forbid", str_strip_whitespace=True):
    name: str = Field(pattern=r"^[A-Za-z0-9 _-]{1,32}$")
    environment: str = Field(default="local", pattern=r"^[a-zA-Z0-9_-]{1,24}$")
    port: int = Field(ge=1024, le=65535)
    path: str = Field(pattern=r"^/[a-zA-Z0-9_/-]{0,90}$")
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"] = "GET"
    status: int = Field(default=200, ge=100, le=599)
    field: str = Field(default="ok", pattern=r"^[a-zA-Z0-9_.-]{0,128}$")
    expected: bool | int | str | float | None = True
    scenarios: list[Literal["dependency", "timeout", "recovery", "business"]] = Field(
        default_factory=list, max_length=4
    )
    headers: dict[str, str] = Field(default_factory=dict, max_length=8)
    body: dict[str, Any] | None = None
    response_schema: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_config(self):
        if (
            "//" in self.path
            or ".." in self.field
            or self.field.startswith(".")
            or self.field.endswith(".")
        ):
            raise ValueError()
        if self.method == "GET" and self.body is not None:
            raise ValueError()
        if (
            len(set(self.scenarios)) != len(self.scenarios)
            or (self.scenarios and (self.method != "GET" or self.port == 8711))
            or ("recovery" in self.scenarios and "dependency" not in self.scenarios)
        ):
            raise ValueError("Recovery requires dependency and adapters require GET")
        for key, value in self.headers.items():
            if (
                not re.fullmatch(r"(?i:accept|accept-language|x-[a-z0-9-]{1,48})", key)
                or not re.fullmatch(r"[ -~]{1,256}", value)
                or key.lower().startswith(
                    ("x-forge-", "x-forwarded", "x-http", "x-original", "x-rewrite")
                )
            ):
                raise ValueError()
        if sensitive(
            [
                self.headers,
                self.body,
                self.expected,
                self.name,
                self.environment,
                self.path,
            ]
        ):
            raise ValueError()
        try:
            json.dumps(self.model_dump(), allow_nan=False)
            schema_guard(self.response_schema)
            Draft202012Validator.check_schema(self.response_schema)
        except (SchemaError, RecursionError):
            raise ValueError("Invalid schema")
        return self


def authorize(p):
    import forge_link

    if p.path == forge_link.PATH:
        raise HTTPException(403, "Reserved adapter path")
    if p.scenarios:
        routes = os.environ.get("FORGE_ROUTES", "").split(",")
        if not all(
            f"GET:{p.port}:{path}" in routes for path in (p.path, forge_link.PATH)
        ):
            raise HTTPException(
                403, "Explicitly approve the health and adapter routes in FORGE_ROUTES"
            )
        try:
            forge_link.key(p.port)
        except (OSError, ValueError, KeyError):
            raise HTTPException(403, "Missing private local pairing")
    if p.port == 8711:
        if p.path in demo and p.method == "GET" and not p.headers:
            return
    elif p.port not in (8712, 5173):
        if p.method == "GET" and str(p.port) == os.getenv("FORGE_PORT"):
            return
        if f"{p.method}:{p.port}:{p.path}" in os.getenv("FORGE_ROUTES", "").split(","):
            return
    raise HTTPException(403, "Target outside allowlist")


missing = object()


def lookup(value, path):
    for part in path.split("."):
        if isinstance(value, dict):
            value = value.get(part, missing)
        elif isinstance(value, list) and part.isdigit() and int(part) < len(value):
            value = value[int(part)]
        else:
            return missing
    return value
