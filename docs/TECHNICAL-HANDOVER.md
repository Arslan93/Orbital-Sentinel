# Orbital Sentinel — technical handover

**As of:** 23 December 2026 (Asia/Kolkata)  
**Repository:** `Arslan93/Orbital-Sentinel`, `main`  
**Current release decision:** keep the release local. No public deployment or `v0.1.0` tag has been made.  
**Licence:** unlicensed by owner choice; third-party reuse is not granted.

## 1. What the system does

Orbital Sentinel is a synthetic mission-control demonstration for PS-02. The standard Silent Shard run contains protected satellite `SAT-01`, eight ordinary debris objects (`DEB-01`–`DEB-08`) and hazardous-styled `SHARD-09`. It generates noisy position, velocity and optical observations; buffers them onboard; applies link latency, jitter, loss, duplication and outages; validates ground delivery; estimates tracks and uncertainty; assesses protected-versus-debris conjunctions; estimates debris size ranges; and produces mission evidence and printable incident reports. A presenter controller guides one reproducible replay through an outage, recovery and Critical demonstration alert.

The seeded flyby is a **demonstration**, not a physical orbit or operational collision prediction. The hidden relative state uses `r₀ = missVector − v_rel × 600 s`, `v_rel=(0.2,0,0) km/s` and perpendicular `missVector=(0,1,0) km`. Its true closest approach is 1 km at 600 simulated seconds after the fixed epoch `2030-01-01T00:00:00Z`. Risk bands are explanatory labels, never collision probabilities. There are no maneuver commands.

## 2. Architecture and trust boundaries

![System architecture](architecture.svg)

```text
ScenarioEngine (private truth, noisy samples)
  → bounded onboard queue (stable observationId and sequence)
  → seeded link emulator (UP / DEGRADED / DOWN / RECOVERING)
  → GroundIngestion (typed validation and deduplication)
  → TrackManager (observation-time Kalman replay)
  → ConjunctionService + SizeEstimator + ground reporting
  → FastAPI read endpoints → Next.js dashboard

ScenarioEngine truth → TruthEvaluator → gated evaluation endpoints only
Browser control → Next.js same-origin session/proxy → FastAPI bearer guard
```

The frontend must never call the simulator or receive direct simulator measurements. `MissionPipeline` in `services/api/app/communication.py` orchestrates the flow and owns the in-memory mission state. The tracker consumes only ground-accepted envelopes. The conjunction service consumes only track estimates, covariance and object kind metadata. The size estimator consumes only delivered brightness, measured range and their uncertainty. `evaluation.py` is the only truth reader outside the simulator. Regular snapshots, link responses, incident exports and reports exclude truth.

All positions are kilometres, velocities kilometres per second, timestamps UTC ISO 8601, and filter/alert lead times simulated seconds. `SimulationClock.speed` is simulated seconds per wall second. Link latency and jitter are wall milliseconds; recovery rate is observations per wall second. Keep these clocks separate when changing metrics.

### Source map

| Area | Owner file | Change rule |
| --- | --- | --- |
| Typed contracts | `services/api/app/models.py` | Update the matching frontend types and API tests with schema changes. |
| Scenario and private truth | `simulation.py` | Preserve seed 2402 and calibrated SAT-01/SHARD-09 geometry unless a correctness test proves a change is needed. |
| Queue, link, ingestion and mission state | `communication.py` | Never bypass ground ingestion; reset all communication state deterministically. |
| Tracking | `tracker.py` | Consume accepted envelopes only; process `observed_at_utc` and sequence order. |
| Conjunctions | `conjunction.py` | Consume tracks only; preserve broad screen and band semantics. |
| Optical size | `size.py` | Invert delivered evidence only; true diameter/reflectivity stay private. |
| Evaluation | `evaluation.py` | Only location outside simulation allowed to compare against truth. |
| Reports | `reporting.py` | Default output excludes evaluation and private truth. |
| API and configuration | `main.py`, `settings.py` | Guard every new write route and validate settings at startup. |
| Browser contract and controls | `apps/web/lib/scenario.ts`, `components/mission-control.tsx` | Browser reads ground API; writes go through the Next.js proxy. |
| Globe and alert evidence | `globe-scene.tsx`, `conjunction-alerts.tsx` | Markers and predicted paths use track estimates. |
| Operator session/proxy | `lib/control-auth.ts`, `app/api/control/` | Keep the token server-side, use the route allowlist and same-origin checks. |

The full scientific equations and all invariants are documented in [README](../README.md) and [contributor rules](../AGENTS.md). Read those before changing simulation, estimation or risk code.

## 3. Data, state and deterministic replay

The standard seed is `2402`, the object count is 10, the speed is 30×, and each object has one observation every 30 simulated seconds. A 50-object stress preset adds ordinary debris while preserving the calibrated pair. Measurement noise is derived from seed, object index and tick; link randomness from seed and packet sequence. No process-global random state is used. An injected monotonic source supports deterministic link and clock tests.

Each observation receives its canonical ID and sequence before joining the bounded onboard queue. A full queue evicts the oldest packet and records a drop. `DOWN` prevents transmission and delivery while ground data ages. `RECOVERING` drains at the configured rate and becomes `UP` only when queued and in-flight packets are gone. Ground ingestion validates the envelope, allowed object and ID, deduplicates by observation ID and does not regress an object's latest sample.

Reset returns a **paused** epoch snapshot and clears queue, in-flight packets, link metrics/events, track state/history/rejections, size evidence, conjunction events/revisions/acks and modified configuration. It replays the epoch's ten samples through the normal communication path. A process restart creates a fresh in-memory scenario. There is no database or cross-replica coordination: operate exactly **one API process/replica**.

Tracking uses a six-state constant-velocity Kalman filter with nonzero acceleration process noise, observation-derived measurement covariance, Joseph covariance update and NIS gate 24. First two accepted samples are `TENTATIVE`, the third is `CONFIRMED`; an age over 60 simulated seconds is `COASTING`, over 180 is `LOST`. Late recovery observations trigger deterministic replay in observation-time and sequence order. Numerical checks reject nonfinite or invalid covariance rather than silently accepting it.

Conjunctions screen protected-versus-debris pairs after both tracks have three accepted samples, refine TCA analytically and propagate both covariances to TCA. The default nominal broad screen is **30 km**. Beyond it there is no active warning, regardless of uncertainty or hazardous styling. Within it, guarded miss is `max(0, nominal miss − min(2σ, 2 km))`; `MEDIUM` requires guarded miss ≤20 km, `HIGH` ≤15 km and lead ≤330 s, and `CRITICAL` ≤5 km and lead ≤120 s. The event retains a stable pair ID, state and severity revision history. The optical size interval uses the documented synthetic signal model and reflectivity bounds 0.2–0.8; size does not affect alert severity.

## 4. API and security contract

FastAPI exposes health (`/healthz`), readiness (`/readyz`), ground snapshot (`GET /api/scenario`), link status/events, track history/rejections/metrics, conjunction list/detail/history/metrics/config, size estimates, mission evidence, CSV/JSON exports, a printable report and an evaluation endpoint. See the exact route table in [README](../README.md#api) or generated `/docs`. The legacy `GET /api/observation` remains ground-sourced. The favicon and icon resolve on both hosts.

Every FastAPI `POST` or `PUT` control route requires `Authorization: Bearer <DEMO_CONTROL_TOKEN>`: scenario start/pause/reset, link control/configuration, conjunction configuration and alert acknowledgement. An absent or wrong token returns `401`; an unconfigured token fails closed with `503`. Structured API errors use an `error.code` and `error.message` object; validation errors include field paths. GET routes remain read-only. This is one shared operator token, not user accounts or RBAC.

The browser never receives the server token in a `NEXT_PUBLIC_*` variable, a bundle, local storage or API response. The operator enters it into the dashboard over HTTPS. `POST /api/control/session` verifies it and sets a four-hour signed HttpOnly, SameSite=Strict cookie. The Next.js proxy has a strict write-route allowlist, validates the request origin and adds the bearer token server-side. Logout clears the cookie. Both hosts need the **same server-only token** at runtime. Browser reads use `NEXT_PUBLIC_API_BASE_URL`; the proxy uses `API_INTERNAL_URL` when set.

Set `ENABLE_EVALUATION_MODE=false` on a public API. This makes `/api/evaluation` and any `include_evaluation=true` mission/report/export request return `403`, including direct API requests. Also set `NEXT_PUBLIC_EVALUATION_MODE=false` for the browser display. The API setting is the actual security gate. Never expose a real token in documentation, shell logs, Git or client variables.

## 5. Running and operating locally

### Docker fallback (recommended handover path)

The ignored `.env` already exists on this workstation with a locally generated token. On a new machine, copy `.env.example` to `.env`, replace the placeholder with a new 32-byte random hex value, and keep the file out of Git. The installed Compose executable here is `docker-compose` (the `docker compose` plugin is unavailable).

```bash
colima start orbital-sentinel       # only on this Mac if its Colima profile is stopped
docker-compose up --build -d
docker-compose ps
python3 scripts/public_smoke.py --api http://127.0.0.1:8000 \
  --web http://localhost:3000 --allow-http --controls
docker-compose logs -f api web
docker-compose down                 # stop the fallback when finished
```

Visit [dashboard](http://localhost:3000) and [API docs](http://localhost:8000/docs). Read `DEMO_CONTROL_TOKEN` from the ignored `.env` locally and enter it in **Operator token**. The API is on port 8000, the frontend on 3000. On 23 December 2026, the two containers rebuilt successfully, the API was healthy, and all 17 automated local smoke checks passed. The containers were left running as the offline fallback at handover.

### Direct processes

Use Python 3.11+ and Node 20+. Install the API with `.venv/bin/python -m pip install -e './services/api[test]'` and the web app with `cd apps/web && npm ci`. Start `.venv/bin/uvicorn app.main:app --app-dir services/api --port 8000` from the repository root and `npm run dev` from `apps/web`. Export the same token to both processes. For production builds, use the provided Dockerfiles; the Next.js app uses `output: standalone`.

The presenter **Run demo** action resets, starts, advances through acquisition, degraded link, outage, store-and-forward, risk escalation and Critical, then caps the clock at 570 simulated seconds for an evidence hold. Pause, Resume, Restart and Exit use existing scenario/link APIs. A complete replay takes about 19 wall seconds at 30×, with phase transitions dependent on browser polling. To return to a known baseline, use Reset; check the paused epoch, ten objects, normal link, zero queue and fresh alert history. Browser polling runs every second, keeps the last valid snapshot on failure and resynchronizes companion data before returning to LIVE.

## 6. Configuration and deployment

| Variable | Scope | Required production value or purpose |
| --- | --- | --- |
| `DEMO_CONTROL_TOKEN` | API and Next.js runtime secret | Same random value on both hosts, at least 32 characters. Never `NEXT_PUBLIC_*`. |
| `CORS_ORIGINS` | API runtime | Exact public HTTPS frontend origin. |
| `ENABLE_EVALUATION_MODE` | API runtime | `false` publicly. |
| `API_REPLICA_COUNT` | API runtime | `1`; set the hosting platform itself to one replica too. |
| `LOG_LEVEL` | API runtime | `INFO` for production. |
| `SCENARIO_SEED` | API runtime | `2402` for the calibrated reference. |
| `SCENARIO_OBJECT_COUNT` | API runtime | `10` normally; `50` only for stress tests. |
| `SCENARIO_TIME_SCALE` | API runtime | `30` default; valid range `(0, 300]`. |
| `NEXT_PUBLIC_API_BASE_URL` | Frontend build time | Public HTTPS API origin; rebuild when it changes. |
| `NEXT_PUBLIC_EVALUATION_MODE` | Frontend build time | `false` publicly; display switch only. |
| `API_INTERNAL_URL` | Next.js runtime | API origin reachable from the frontend host. |

Deploy the FastAPI and Next.js Dockerfiles as separate HTTPS services. Configure CORS before the browser is built and use `/readyz` as the API readiness probe. Validate the production environment with `python3 scripts/public_smoke.py --api https://api-domain --web https://frontend-domain --controls` while providing the token through the process environment. Then run the browser flow on desktop and mobile: ten objects; operator login; presenter to Critical; DOWN queue growth and stale data; recovery to UP; Mission Evidence; JSON/CSV downloads; A4 report print; Reset; evaluation `403`; favicon/icon `200`. The smoke script itself resets the live scenario when `--controls` is supplied, so do not run it during a presentation.

The owner chose to **keep this release local**. There is no authorized personal hosting destination, public URL or public smoke result. Do not tag/publish `v0.1.0` until the owner changes that decision and the public gate in [release draft](RELEASE-v0.1.0.md) passes.

## 7. Verification and current evidence

| Gate | Latest recorded result |
| --- | --- |
| Backend unit/API suite | 52 passed, 0 pytest warnings after release hardening. |
| Frontend | `npm run typecheck` and `npm run build` passed. |
| Local HTTP release smoke | 17 checks passed on direct processes and on Docker Compose. |
| Local browser QA | Desktop 1440×900 and mobile 390×844: ten objects, outage staleness, Critical after recovery, no page/console errors, no horizontal overflow. Browser plugin was unavailable, so Chrome/Playwright was used. |
| CI | The latest verified pushed commit `6ea2df4` had green backend and frontend jobs. |
| Longer tests | README records three presenter replays, a 15-minute stability test, 50-object benchmark, keyboard/reduced-motion checks and A4 print preview from Milestone 7. |

Reproduce the core gate with `./scripts/test.sh` from the root. `./scripts/verify.sh` also benchmarks a running API. `scripts/stability.py` performs the 15-minute readiness/snapshot check; `scripts/benchmark.py` supports the standard and 50-object configurations. The suite covers seed replay, truth separation, link delay/loss, tracking and covariance, alert geometry/lifecycle, size intervals, export privacy, API schema, authentication and fail-closed settings. Use [AGENTS.md](../AGENTS.md) as the change checklist.

The offline fallback verification commit `b7f1f96` reached `origin/main` before this document was added. This Mac's Git credential helper still identified as `Office50505`; a personal `Arslan93` GitHub CLI login was started and not completed. Confirm the remote state before the next push, and do not use the office identity. No `v0.1.0` tag exists.

## 8. Troubleshooting and known limits

| Symptom | First checks / action |
| --- | --- |
| Frontend says OFFLINE or retains stale data | Check `/readyz`, browser API origin and CORS; let polling resynchronize. The last valid snapshot remains visible and labelled stale. |
| Controls disabled or return `401` | Verify operator login, matching runtime tokens and cookie/origin behavior. `503` means the API token is unconfigured. |
| Evaluation returns `403` | Expected when evaluation mode is disabled. Never enable it on a public API to show reference truth. |
| Presenter differs in wall-clock timing | Check browser polling, time scale, link configuration and host load. The simulated 570-second hold is exact; phase transitions occur at polls. |
| No conjunction alert | Confirm both tracks have three accepted samples, normal/working link and pair inside the nominal 30 km broad screen. Reset before comparing the seeded reference. |
| Docker daemon unavailable on this Mac | `colima list`, then `colima start orbital-sentinel`; use `docker-compose`, not the missing `docker compose` plugin. |
| Web build points to wrong API | Change `NEXT_PUBLIC_API_BASE_URL` and **rebuild** the frontend; runtime changes alone do not replace build-time public variables. |

The system has no persistence, shared state, user accounts, RBAC, WebSocket streaming, real TLE/SGP4 catalogue, real sensor input or operational collision probability. A replica restart resets the mission. Polling can shift displayed phase transitions by one interval. Synthetic optical size bounds depend on assumed reflectivity and signal uncertainty. Local browser performance and benchmark figures depend on the device; the [README evidence table](../README.md#verification-and-known-limits) gives the recorded conditions. Docker's classic-builder fallback and pip root-user messages were build warnings, not startup failures.

## 9. Ownership and next steps

The next maintainer should begin with this document, [README](../README.md), [AGENTS.md](../AGENTS.md) and the [release draft](RELEASE-v0.1.0.md). Preserve the observation pipeline and truth boundary in every change. Run the backend suite and frontend type/build checks before merging. For a public release, first obtain an owner-controlled hosting account and personal GitHub authentication, deploy one API replica and the separate frontend, run the public desktop/mobile smoke gate, capture deployed screenshots and a three-to-five-minute backup demo, then create and push the annotated `v0.1.0` tag and publish the release. The [architecture diagram](architecture.svg), [pitch deck](Orbital-Sentinel-Pitch-v0.1.0.pptx) and [local screenshot set](screenshots/local-critical-desktop.png) are already prepared.
