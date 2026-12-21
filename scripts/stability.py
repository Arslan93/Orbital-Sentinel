#!/usr/bin/env python3
"""Poll readiness and ground snapshots for the requested wall-clock duration."""
import argparse
import json
import time
import urllib.request

parser = argparse.ArgumentParser()
parser.add_argument("--url", default="http://127.0.0.1:8000")
parser.add_argument("--minutes", type=float, default=15)
parser.add_argument("--interval", type=float, default=2)
args = parser.parse_args()
started = time.monotonic()
checks = failures = 0
while True:
    for path in ("/readyz", "/api/scenario"):
        try:
            with urllib.request.urlopen(args.url + path, timeout=10) as response:
                body = json.load(response)
            if path == "/api/scenario" and not body["scenario"]["objects"]:
                raise ValueError("empty scenario")
        except Exception as error:
            failures += 1
            print(f"failure {checks}: {error}", flush=True)
    checks += 1
    elapsed = time.monotonic() - started
    if elapsed >= args.minutes * 60:
        break
    time.sleep(min(args.interval, max(0, args.minutes * 60 - elapsed)))
print(json.dumps({"elapsed_s": round(time.monotonic() - started, 2),
                  "cycles": checks, "requests": checks * 2, "failures": failures}))
raise SystemExit(1 if failures else 0)
