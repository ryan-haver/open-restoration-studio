"""Optional workspace policy for a private, authenticated reverse proxy."""

import json
import os
import re
from contextvars import ContextVar
from hmac import compare_digest
from pathlib import Path

from aiohttp import web

ACTOR = web.RequestKey("studio_actor", str)
CURRENT = ContextVar("studio_identity", default=None)
ROLES = {"admin", "editor", "reviewer", "approver", "viewer"}
SUBJECT = re.compile(r"[A-Za-z0-9][A-Za-z0-9@._-]{0,63}")


def policy(file):
    try:
        if file.is_absolute() and file.is_file() and file.stat().st_size < 1024 * 1024:
            data = json.loads(file.read_bytes())
            key = data["gatewayKey"]
            users = data["members"]
            if (
                isinstance(key, str)
                and re.fullmatch("[!-~]{32,256}", key)
                and isinstance(users, dict)
                and users
                and all(
                    SUBJECT.fullmatch(s) and role in ROLES for s, role in users.items()
                )
            ):
                return key, users
    except (OSError, ValueError, KeyError, TypeError):
        pass
    raise ValueError("Check the private team file, gateway key and workspace roles.")


def deny():
    raise web.HTTPForbidden(
        text=json.dumps(
            {"error": "This workspace role cannot perform that operation."}
        ),
        content_type="application/json",
    )


def permission(req, role):
    path = req.path
    if path == "/v1/capacity" and req.method == "POST":
        return True
    if path.startswith("/v1/backups") or path in {
        "/v1/quit",
        "/api/quit",
        "/v1/storage",
        "/v1/audit",
    }:
        return role == "admin"
    if req.method in {"GET", "HEAD"}:
        return True
    if path.startswith(("/api/", "/review/")):
        if path.endswith("/notes/restore"):
            return role == "admin"
        return role in {"admin", "editor", "reviewer"}
    if path.endswith("/action") and path.startswith("/v1/episodes/"):
        return role in {"admin", "editor", "approver"}
    return role in {"admin", "editor"}


def middleware():
    source = os.environ.get("STUDIO_TEAM_FILE")
    file = Path(source) if source is not None else None
    if file is not None:
        policy(file)  # Fail startup even before the first authenticated request.

    @web.middleware
    async def access(req, handler):
        if file is None or req.path == "/healthz":
            return await handler(req)
        try:
            key, members = policy(file)
        except ValueError:
            raise web.HTTPServiceUnavailable(
                text="Workspace membership unavailable."
            ) from None
        if req.path == "/readyz":
            return await handler(req)
        names = req.headers.getall("X-Studio-User", [])
        keys = req.headers.getall("X-Studio-Gateway", [])
        if (
            len(keys) != 1
            or len(names) != 1
            or not compare_digest(keys[0].encode(), key.encode())
            or names[0] not in members
        ):
            deny()
        name = names[0]
        role = members[name]
        if not permission(req, role):
            deny()
        req[ACTOR] = name
        token = CURRENT.set({"id": name, "role": role})
        try:
            return await handler(req)
        finally:
            CURRENT.reset(token)

    return access


def action(store, episode, name, fields):
    person = CURRENT.get()
    if person is None:
        return
    if name == "withdrawCaptions" and person["role"] == "approver":
        return
    if name not in ("approve", "approveCaptions"):
        if person["role"] == "approver":
            deny()
        return
    if person["role"] != "approver":
        deny()
    # This rule survives role changes. Older anonymous work must be restaged.
    editors = set()
    for row in store.sql(
        "SELECT event,receipt FROM decisions WHERE episode=?", episode
    ):
        if row["event"] == "release":
            continue
        record = json.loads(row["receipt"])
        if isinstance(record, dict):
            actor = record.get("_actor")
            if isinstance(actor, dict) and actor.get("role") in {"admin", "editor"}:
                editors.add(actor["id"])
    if not editors or person["id"] in editors:
        deny()
    if name == "approve":
        fields["name"] = person["id"]


def capabilities():
    person = CURRENT.get()
    return {
        "team": person,
        "audioSaves": True,
        "savePermission": not person
        or person["role"] in {"admin", "editor", "reviewer"},
    }


def authored(row):
    user = CURRENT.get()
    return {**row, "author": user["id"]} if user and isinstance(row, dict) else row
