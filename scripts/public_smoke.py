#!/usr/bin/env python3
"""Read-only checks for the separately hosted release; --controls adds a reset check."""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import os
import urllib.error
import urllib.request


def fetch(
    opener: urllib.request.OpenerDirector,
    base: str,
    path: str,
    *,
    method: str = "GET",
    data: dict[str, object] | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, bytes, dict[str, str]]:
    body = None if data is None else json.dumps(data).encode()
    request = urllib.request.Request(
        base.rstrip("/") + path,
        data=body,
        method=method,
        headers={**({"Content-Type": "application/json"} if body is not None else {}), **(headers or {})},
    )
    try:
        response = opener.open(request, timeout=15)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        return response.status, response.read(), dict(response.headers.items())


def expect(label: str, actual: int, expected: int) -> None:
    if actual != expected:
        raise SystemExit(f"FAIL {label}: HTTP {actual}, expected {expected}")
    print(f"PASS {label}: HTTP {actual}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", required=True, help="Public API origin")
    parser.add_argument("--web", required=True, help="Public frontend origin")
    parser.add_argument("--allow-http", action="store_true", help="Local-only test")
    parser.add_argument("--controls", action="store_true", help="Log in and reset the live scenario")
    args = parser.parse_args()
    if not args.allow_http and not (args.api.startswith("https://") and args.web.startswith("https://")):
        parser.error("Public smoke targets must use HTTPS")
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    for path in ("/healthz", "/readyz"):
        status, _, _ = fetch(opener, args.api, path)
        expect(f"API {path}", status, 200)
    status, body, _ = fetch(opener, args.api, "/api/scenario")
    expect("scenario snapshot", status, 200)
    objects = json.loads(body)["scenario"]["objects"]
    if len(objects) != 10:
        raise SystemExit(f"FAIL standard object count: {len(objects)}, expected 10")
    print("PASS standard object count: 10")
    for base, host in ((args.api, "API"), (args.web, "frontend")):
        for path in ("/favicon.ico", "/icon.svg"):
            status, _, _ = fetch(opener, base, path)
            expect(f"{host} {path}", status, 200)
    status, _, _ = fetch(opener, args.web, "/")
    expect("frontend dashboard", status, 200)
    status, _, _ = fetch(opener, args.api, "/api/evaluation")
    expect("evaluation disabled", status, 403)
    status, _, _ = fetch(opener, args.api, "/api/scenario/reset", method="POST")
    expect("API control without token", status, 401)
    status, _, _ = fetch(
        opener, args.api, "/api/scenario/reset", method="POST",
        headers={"Authorization": "Bearer invalid-release-smoke-token"},
    )
    expect("API control with wrong token", status, 401)
    status, _, _ = fetch(
        opener, args.web, "/api/control/scenario/reset", method="POST",
        headers={"Origin": args.web.rstrip("/")},
    )
    expect("frontend proxy without session", status, 401)

    if args.controls:
        token = os.environ.get("DEMO_CONTROL_TOKEN", "")
        if not token:
            parser.error("--controls requires DEMO_CONTROL_TOKEN in the process environment")
        origin = {"Origin": args.web.rstrip("/")}
        status, _, _ = fetch(
            opener, args.web, "/api/control/session", method="POST",
            data={"token": token}, headers=origin,
        )
        expect("operator login", status, 200)
        status, body, _ = fetch(
            opener, args.web, "/api/control/scenario/reset", method="POST", headers=origin,
        )
        expect("authenticated proxy reset", status, 200)
        snapshot = json.loads(body)
        if snapshot["clock"]["elapsed_sim_seconds"] != 0 or snapshot["clock"]["running"]:
            raise SystemExit("FAIL reset did not return the paused epoch")
        print("PASS reset returns paused epoch")
        status, _, _ = fetch(opener, args.web, "/api/control/session", method="DELETE", headers=origin)
        expect("operator logout", status, 200)
    print("Automated smoke checks passed. Complete the presenter, export, print and mobile checks in a browser.")


if __name__ == "__main__":
    main()
