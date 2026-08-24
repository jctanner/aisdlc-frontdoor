#!/usr/bin/env python3
"""Seed Jira project versions from the STRAT creator pipeline settings.

This deliberately talks to Jira over REST.  It does not import the emulator's
Python package or open its database; the emulator remains the system that owns
version persistence.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = PROJECT_ROOT / "checkouts" / "strat-creator-plugin" / "config" / "pipeline-settings.yaml"


def jira_request(server: str, user: str, token: str, path: str, *, payload: dict | None = None) -> dict:
    headers = {"Accept": "application/json"}
    credentials = base64.b64encode(f"{user}:{token}".encode()).decode()
    headers["Authorization"] = f"Basic {credentials}"
    body = None
    if payload is not None:
        body = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        f"{server.rstrip('/')}{path}",
        data=body,
        headers=headers,
        method="POST" if body is not None else "GET",
    )
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.loads(response.read().decode())


def wait_for_jira(server: str, user: str, token: str) -> None:
    deadline = time.monotonic() + 45
    while True:
        try:
            jira_request(server, user, token, "/rest/api/2/project/RHAIRFE")
            return
        except (OSError, urllib.error.HTTPError, urllib.error.URLError) as exc:
            if time.monotonic() >= deadline:
                raise RuntimeError(f"Jira emulator did not become ready: {exc}") from exc
            time.sleep(1)


def seed_project(server: str, user: str, token: str, project_key: str, version_names: list[str]) -> int:
    project = jira_request(server, user, token, f"/rest/api/2/project/{project_key}")
    existing = {version.get("name") for version in project.get("versions", [])}
    created = 0
    for name in version_names:
        if name in existing:
            continue
        jira_request(
            server,
            user,
            token,
            "/rest/api/2/version",
            payload={"project": {"key": project_key}, "name": name, "released": False},
        )
        created += 1
    return created


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--keep-alive",
        action="store_true",
        help="Keep the process alive after seeding for use as a Honcho Procfile member",
    )
    args = parser.parse_args()
    server = os.getenv("JIRA_SERVER", "http://127.0.0.1:18080")
    user = os.getenv("JIRA_USER", "admin")
    token = os.getenv("JIRA_TOKEN", "jira-emulator-default-token")
    config_path = Path(os.getenv("STRAT_CREATOR_CONFIG", str(DEFAULT_CONFIG)))
    if not config_path.is_file():
        print(f"STRAT creator config not found: {config_path}", file=sys.stderr)
        return 2
    config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    version_names = list(dict.fromkeys(config.get("jql", {}).get("target_versions", [])))
    if not version_names:
        print(f"No target_versions found in {config_path}", file=sys.stderr)
        return 2

    wait_for_jira(server, user, token)
    created = sum(seed_project(server, user, token, project, version_names) for project in ("RHAIRFE", "RHAISTRAT"))
    print(f"Seeded {created} Jira versions from {config_path}")
    if args.keep_alive:
        while True:
            time.sleep(3600)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
