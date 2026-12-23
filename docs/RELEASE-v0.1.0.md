# Orbital Sentinel v0.1.0 — release draft

**Status:** Prepared locally. Publish only after the personal-account deployment passes the public smoke test. The tag and GitHub release have not been created.

Orbital Sentinel is a synthetic mission-control demonstration for the PS-02 hackathon. It simulates ten tracked objects, noisy observations, communication loss, buffered recovery, Kalman estimates, an explainable conjunction alert, size evidence and a printable incident report. Its seeded Silent Shard encounter has a true 1 km miss at 600 simulated seconds.

## Architecture and presentation assets

- [Architecture diagram](architecture.svg)
- [Editable five-minute pitch deck](Orbital-Sentinel-Pitch-v0.1.0.pptx), with speaker notes
- [Local presenter desktop screenshot](screenshots/local-presenter-desktop.png)
- [Local outage desktop screenshot](screenshots/local-outage-desktop.png)
- [Local Critical desktop screenshot](screenshots/local-critical-desktop.png)
- [Local Critical mobile screenshot](screenshots/local-critical-mobile.png)
- Public desktop and mobile screenshots: pending capture from the deployed build
- Three-to-five-minute backup video: pending capture
- Public frontend URL: pending personal-account deployment
- Public API URL: pending personal-account deployment

## Reference evidence

| Measure | Seeded reference result | Scope |
| --- | ---: | --- |
| Objects | 10 | Standard scenario, seed 2402 |
| True TCA and miss | 600 simulated s; 1.0 km | Private evaluator |
| First Medium / High / Critical | 60 / 300 / 510 simulated s | Normal link, 30 s assessment cadence |
| Detection lead | 540 simulated s | Private evaluator |
| Raw / filtered position RMSE | 14.18 / 6.45 km | Reference evaluation run; 54.49% improvement |
| SHARD-09 estimated size | About 0.49–1.16 m | Ground-delivered optical evidence |
| SHARD-09 true size | 0.8 m | Private evaluator only |
| Local recovery | 3.00 wall s; peak queue 34 | Release-hardening replay; public timing may differ |

The risk bands are configurable **demonstration labels**, not operational collision probabilities. Orbital paths, optical response and communication are synthetic; no maneuver execution is provided. A public deployment disables evaluation mode and excludes private truth from ordinary APIs and reports.

The offline Docker Compose fallback was rebuilt and passed all 17 automated smoke checks locally on 23 December 2026. This does not substitute for the public HTTPS smoke test or desktop/mobile browser inspection on the deployed build.

## Setup

See the [README](../README.md) for local Python/Node setup, Docker Compose, control-token configuration, deployment variables, test commands and the offline fallback. The API must run with exactly one replica because scenario state is in memory. Set the same server-only `DEMO_CONTROL_TOKEN` on both hosts; never place it in `NEXT_PUBLIC_*` or the client bundle.

## Licence and attribution

The owner chose to keep this release **unlicensed**. No permission for third-party reuse is granted by the repository. Earth day and night textures are from the [Three.js examples](https://threejs.org/examples/); see the README for source links. The pitch deck's orbit art is an editable illustration created for this project.

## Public release gate

1. Deploy the API and Next.js frontend under the owner's personal hosting account with HTTPS, production CORS and evaluation disabled.
2. Run `python3 scripts/public_smoke.py --api https://api-domain --web https://frontend-domain --controls` with `DEMO_CONTROL_TOKEN` in the process environment. Then verify the full presenter flow through Critical and UP recovery, Mission Evidence, exports, A4 report and mobile layout in a browser.
3. Capture real deployed screenshots and a backup video. Record public URLs above.
4. Confirm GitHub Actions is green for the release commit, then create and push the annotated `v0.1.0` tag and publish the GitHub release using this content.
