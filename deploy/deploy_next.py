#!/usr/bin/env python3
"""Legt den Parallel-Stack "bgmon-next" an oder aktualisiert ihn (letzter Schritt von docker-next.yml).

Die Werte kommen bei jedem Lauf aus dem Portainer-Stack "bgmon", und zwar nur die Variablen, die
portainer-stack.next.yml nennt. Der Stack "bgmon" selbst wird ausschliesslich gelesen.
"""

from __future__ import annotations

import os
import pathlib
import re
import sys

from deploy import ENDPOINT_ID, api

STACK_FILE = pathlib.Path(__file__).resolve().parent / "portainer-stack.next.yml"
STACK_NAME = "bgmon-next"
SOURCE_STACK = "bgmon"


def main() -> int:
    url = (os.environ.get("PORTAINER_URL") or "").rstrip("/")
    key = os.environ.get("PORTAINER_API_KEY") or ""
    if not url or not key:
        print("!! PORTAINER_URL/PORTAINER_API_KEY fehlen: NICHT deployt")
        return 1

    _, stacks = api(url, key, "/stacks")
    by_name = {s["Name"]: s for s in stacks or [] if str(s.get("EndpointId")) == ENDPOINT_ID}
    if SOURCE_STACK not in by_name:
        print(f"!! Stack '{SOURCE_STACK}' nicht gefunden: NICHT deployt")
        return 1

    content = STACK_FILE.read_text(encoding="utf-8")
    wanted = set(re.findall(r"\$\{(\w+)\}", content))
    env = [e for e in by_name[SOURCE_STACK].get("Env") or [] if e["name"] in wanted]
    missing = wanted - {e["name"] for e in env}
    if missing:
        print(f"!! Variablen fehlen in '{SOURCE_STACK}': {', '.join(sorted(missing))}")
        return 1

    payload = {"StackFileContent": content, "Env": env}
    existing = by_name.get(STACK_NAME)
    if existing:
        status, _ = api(url, key, f"/stacks/{existing['Id']}?endpointId={ENDPOINT_ID}",
                        {**payload, "Prune": False, "PullImage": True}, method="PUT")
        action = "aktualisiert"
    else:
        _, info = api(url, key, f"/endpoints/{ENDPOINT_ID}/docker/info")
        status, _ = api(url, key, f"/stacks/create/swarm/string?endpointId={ENDPOINT_ID}",
                        {**payload, "Name": STACK_NAME,
                         "SwarmID": info["Swarm"]["Cluster"]["ID"]}, method="POST")
        action = "angelegt"
    print(f"Portainer: HTTP {status}, Stack '{STACK_NAME}' {action} ({len(env)} Variablen)")
    return 0 if status in (200, 201) else 1


if __name__ == "__main__":
    sys.exit(main())
