# Orbital Sentinel

New maintainers: start with the [technical handover](docs/TECHNICAL-HANDOVER.md) for architecture boundaries, security, operations, verification and release status.

PS-02 Orbital Sentinel is a web-based mission-control prototype. Milestone 7 adds a guided presenter replay, explicit connection states, accessibility improvements and separate-host deployment packaging to the calibrated **Silent Shard** encounter.

## Current scenario

The scenario contains exactly ten objects: protected satellite `SAT-01`, ordinary debris `DEB-01` through `DEB-08`, and hazardous debris `SHARD-09`. The default seed is `2402` and the fixed scenario epoch is `2030-01-01T00:00:00Z`. The simulator starts running at 30 simulated seconds per real second. It produces one deterministic noisy observation per object every 30 simulated seconds.

Reset returns the clock to the epoch and pauses. Start resumes from the paused scenario time; Pause freezes it. SAT-01 and the ordinary debris follow simplified circular paths. SHARD-09 follows a synthetic relative flyby anchored to SAT-01: `v_rel = (0.2, 0, 0) km/s`, `missVector = (0, 1, 0) km`, and `r₀ = missVector − v_rel × 600 s = (−120, 1, 0) km`. The miss vector is perpendicular to relative velocity, so truth reaches its unique 1.0 km minimum at **2030-01-01 00:10:00 UTC**, strictly inside the 900-second horizon. This is a calibrated demonstration trajectory, not a physical orbit model. “Hazardous” controls styling only; it does not enter severity calculations.

All positions use **kilometres**, all velocities use **kilometres per second**, and timestamps are timezone-aware **UTC**. The browser plots Kalman track estimates derived from ground-ingested observations. Orbit truth and orbital parameters stay inside the backend simulator and are absent from public responses.

## Communication architecture

```text
private simulator truth → noisy observations → sequence-numbered onboard queue
→ seeded link emulator → validating and deduplicating ground ingestion
→ ground-only Kalman tracker → track-only conjunction service
→ ground snapshot API → browser
                         ↘ separate evaluation-only truth comparison
```

The frontend receives only **ground-ingested** observations and estimates produced from them. During an outage, the onboard queue fills, the last ground observations age, and tracks predict forward with growing uncertainty. In recovery, the backlog drains at `recovery_rate_per_s` observations per wall-clock second; the link returns to `UP` when both the queue and in-flight packets are empty. A full queue evicts its oldest observation and increments `dropped`. Ground ingestion validates the wire envelope and canonical observation ID, rejects duplicates, and keeps the newest sample for each object.

Link states are `UP`, `DEGRADED`, `DOWN` and `RECOVERING`. Dashboard controls select normal, degraded, outage and recovery. The degraded preset applies at least 500 ms latency, 100 ms jitter and 30% loss. Normal and recovery use the configured link values. Link randomness comes from the scenario seed and packet sequence number. Reset clears queue, in-flight packets, events and metrics, restores default configuration, then passes the epoch's ten observations through the normal link as a fresh baseline.

## Kalman tracking

`GroundIngestion` hands only validated, deduplicated observations to `TrackManager`. The tracker module has no simulator import or truth access. Each object has a six-element state `x = [position_km(3), velocity_km_s(3)]` and a 6×6 covariance `P`. Updates use the observation's `observed_at_utc`, not receive time. Late buffered observations trigger a deterministic per-object replay in observation-time and sequence-number order.

For simulated time step `Δt`, the constant-velocity prediction uses:

```text
F = [[I, Δt I], [0, I]]
x⁻ = F x,  P⁻ = F P Fᵀ + Q
Q = σₐ² [[Δt⁴/4 I, Δt³/2 I], [Δt³/2 I, Δt² I]]
σₐ = 0.01 km/s²
```

The six-component measurement is position and velocity, with `H = I₆` and `R = diag(σposition² × 3, σvelocity² × 3)` from each observation. The update uses residual `y = z − Hx⁻`, innovation `S = HP⁻Hᵀ + R`, gain `K = P⁻HᵀS⁻¹`, `x = x⁻ + Ky`, and Joseph covariance `P = (I−KH)P⁻(I−KH)ᵀ + KRKᵀ`. Measurements with `NIS = yᵀS⁻¹y > 24` are rejected with a recorded reason. Nonfinite states, measurements and covariances, asymmetric covariances and materially negative eigenvalues are rejected.

A track is `TENTATIVE` for its first two accepted samples, `CONFIRMED` from the third, `COASTING` when the last accepted observation is more than 60 simulated seconds old, and `LOST` after 180 simulated seconds. Current estimates predict to scenario time without altering the committed observation-time filter state. The globe renders these estimates; its selected 2σ spatial envelope is enlarged for visibility (×8 with display limits), while telemetry gives the physical position and velocity σ, age, residual, NIS and accepted/rejected counts.

Outside the simulator, only `TruthEvaluator` accesses truth, through the explicit `/api/evaluation` endpoint. The optional dashboard overlay shows the last raw ground measurement and current simulator truth for the selected object; the two overlays can have different timestamps during an outage. Evaluation compares raw and filtered positions against truth at each accepted observation time and reports both position RMSE values. Regular scenario, track and link responses contain no truth.

## Conjunction prediction and risk semantics

The conjunction service consumes only current `TrackSummary` estimates, covariance and object kind metadata. It never reads simulator truth or raw observations. It considers protected-satellite/debris pairs only after **both** tracks have at least three accepted samples. For each pair, it samples constant-velocity relative distance every 30 simulated seconds over the configurable 900-second future horizon. A half-step travel margin prevents a fast crossing from slipping between coarse samples. A pair is screened out when its refined **nominal future miss** exceeds the configurable **30 km broad screen**, regardless of uncertainty or hazardous styling.

For a screened pair, relative position `r = p_debris − p_protected` and relative velocity `v = v_debris − v_protected` give analytical `t_TCA = clamp(−r·v / (v·v), 0, horizon)`; zero relative speed gives `t_TCA = 0`. Miss distance is `||r + v t_TCA||`, and relative speed is `||v||`. Each 6×6 covariance is propagated to TCA with `F P Fᵀ + Q`. The **forecast** acceleration sigma is configurable and defaults to `0.00001 km/s²`, reflecting the synthetic near-constant-relative-velocity flyby; the Kalman track update retains its existing `0.01 km/s²` process model. Their position blocks are added as `Σ = P_protected,position + P_debris,position`. The largest-axis one-sigma radius is `σ = sqrt(λmax(Σ))`; normalized miss is `sqrt(r_TCAᵀ Σ_regularized⁻¹ r_TCA)`. Singular covariances use a small positive eigenvalue floor for a finite diagnostic result.

**Risk is a configurable demonstration band, not an operational collision probability.** The uncertainty allowance is `min(2σ, 2 km)` by default; guarded miss is `max(0, nominal miss − allowance)`. Capping the allowance prevents a large long-horizon covariance from turning a far nominal miss into an urgent alert. After the hard 30 km nominal screen, default bands are: **CRITICAL** when guarded miss ≤5 km *and* TCA lead ≤120 simulated seconds; **HIGH** when guarded miss ≤15 km *and* lead ≤330 seconds; **MEDIUM / warning** when guarded miss ≤20 km; otherwise **LOW**. Thresholds, lead gates, forecast noise and allowance cap are configurable through `/api/conjunctions/config` and displayed in the UI. Normalized miss is diagnostic only.

With seed `2402`, normal link and 30-second assessment cadence, the first confirmed assessment is **MEDIUM at 00:01:00**, then **HIGH at 00:05:00**, then **CRITICAL at 00:08:30**. With continuous assessment, the critical lead gate is crossed at about 00:08:16. At first detection, the estimated TCA is 00:10:36.515516 UTC, predicted miss is 11.6321 km, relative speed is 0.199176 km/s and combined TCA position σ is 9.6030 km. Evaluation-only truth gives a TCA error of 36.515516 s, miss error of 10.6321 km and true detection lead of 540 s. By 00:08:30, predicted TCA error has fallen to 4.793127 s and miss error to 3.4425 km. These are noisy demonstration estimates, not flight-quality predictions.

A deterministic outage example begins at 00:04:30. After 120 simulated seconds of lost contact, the queue holds 40 observations, the input is visibly stale and the band is HIGH because the lead gate has been crossed. The full propagated combined σ rises to 544.3 km; the guarded-miss allowance remains capped at 2 km. Draining the backlog returns the link to UP, clears the stale flag and reduces σ to 4.27 km while keeping the event ID and revision history.

Event IDs are stable per pair. New events are `OPEN`, become `MONITORING` on subsequent assessment, and can be `ACKNOWLEDGED`. A severity increase reopens an acknowledged alert. `CLEARED` means the pair no longer passes the demo screen; `PASSED` means a fresh pair left the screen after its predicted encounter and grace period. Band revisions and state transitions are retained in event history without duplicating the event. Reset clears events, revisions, configuration changes and acknowledgements, restoring deterministic defaults.

The optional evaluation endpoint alone compares the prediction with simulator truth. It reports TCA error, miss-distance error and truth detection lead time **only when a true minimum is inside the configured horizon**. If the truth minimum falls on a horizon boundary, those errors are `null` and the boundary condition is explicit. The calibrated seeded pair has an interior minimum at first detection. No maneuver execution is provided.

## Debris size and mission evidence

Debris have private simulator diameter and reflectivity. The calibrated SHARD-09 truth is **0.8 m** diameter and **0.35** reflectivity. The synthetic normalized optical signal is `signal = 10,000 × reflectivity × diameter_m² / range_km²`. Each debris observation carries a nonnegative noisy signal, its positive signal sigma, a noisy measured range from SAT-01 and range sigma. Signal noise is seeded by scenario seed, object index and observation tick. The signal and range travel through the same onboard queue, link and validating ground ingestion as position measurements. The estimator receives only accepted ground envelopes; it has no simulator or truth import.

For each delivered sample, inversion uses assumed reflectivity **0.2–0.8** and ±2σ bounds on signal and measured range. Lower and upper diameter endpoints are obtained by using low signal/range with high reflectivity, and high signal/range with low reflectivity. The combined interval uses the **median lower endpoint and median upper endpoint**, making a single extreme sample unable to dominate a multi-sample estimate. This is a conservative demonstration range under the stated reflectivity and noise assumptions, not a measured physical diameter. At scenario time 00:01:00, SHARD-09 has **3** delivered size samples and an estimated **0.5002–1.1764 m** interval (width **0.6762 m**), covering the hidden 0.8 m truth. Only `/api/evaluation` or mission evidence with `include_evaluation=true` can reveal true diameter, reflectivity and coverage.

Mission Evidence combines track counts and accepted/rejected samples, uncertainty history from accepted track entries, **observation-to-ground wall age** mean/p50/p95, transport p50/p95, recovery age p50/p95, last outage duration, peak retained onboard queue, last recovery duration, size intervals and conjunction counts. Observation age uses the exact observed tick time projected onto the monotonic wall clock and the actual ground-ingestion time, including polling, outage and recovery waits. Transport delay measures transmit-to-accept time. Recovery age includes only packets sent in `RECOVERING`. Outage duration is wall time from `DOWN` until the next link transition. A **0 ms transport p50** is valid for the configured zero-latency emulator baseline and makes no claim about physical satellite latency. During a paused-clock drain, wall age continues to grow while simulation time does not. Evaluation mode additionally provides raw/filtered RMSE and improvement, size interval coverage, TCA/miss errors and detection lead. With evaluation mode off, mission and incident exports omit evaluation data.

The incident report is a printable HTML page with prediction, size assumptions, communication, tracking, thresholds, revisions and disclaimers. JSON incident evidence and CSV mission metrics are downloadable. Default report and exports contain no simulator truth or evaluation metrics. No size estimate influences conjunction severity, and no maneuver command is available.

## Repository

```text
apps/web/                  Next.js, React, TypeScript, Tailwind CSS, Three.js
  app/                     App Router page, layout, global styles
  components/              Mission-control UI, communication panel and 3D globe
  components/conjunction-alerts.tsx  Alert rail, evidence and relative-distance chart
  lib/scenario.ts           Typed client contract and API calls
  lib/observation.ts        Milestone 1 compatibility client
  public/textures/         Local Earth textures
services/api/              FastAPI and NumPy
  app/models.py            Typed scenario, observation and link contracts
  app/simulation.py        Seeded scenario, private truth, clock and noisy observations
  app/communication.py     Onboard queue, link emulator and ground ingestion
  app/tracker.py           Ground-only Kalman filter, lifecycle and history
  app/evaluation.py        Evaluation-only truth, coverage and RMSE calculations
  app/size.py              Ground-only optical size inversion and robust combination
  app/reporting.py         Printable incident HTML and CSV metrics export
  app/conjunction.py       Track-only geometry, covariance, bands and event lifecycle
  app/main.py              Ground-facing API routes
  app/settings.py          Validated environment configuration
  tests/                   Determinism, separation, clock, link and API tests
docs/design/               First-screen visual concept
scripts/                   Local development, verification and HTTP benchmarks
compose.yaml                Local two-service container stack
.github/workflows/verify.yml CI backend and frontend checks
AGENTS.md                  Architecture and contribution rules
```

## API

| Method | Path | Result |
| --- | --- | --- |
| `GET` | `/api/scenario` | Scenario, clock, ground observations, link status and track summaries |
| `GET` | `/healthz`, `/readyz` | Liveness and initialized-pipeline readiness |
| `POST` | `/api/scenario/start` | Resume the clock and return a ground snapshot |
| `POST` | `/api/scenario/pause` | Pause the clock and return a ground snapshot |
| `POST` | `/api/scenario/reset` | Reset scenario and communication state; return a paused epoch snapshot |
| `GET` | `/api/observation` | Legacy `SAT-01` shape sourced from ground; `503` if unavailable |
| `GET` | `/api/link/status` | State, configuration, queue, contact, age and counters |
| `GET` | `/api/link/events` | Recent communication events (most recent 100 retained) |
| `POST` | `/api/link/control` | Set `{"mode":"normal|degraded|outage|recovery"}`; return a ground snapshot |
| `PUT` | `/api/link/config` | Replace link configuration; return status |
| `GET` | `/api/tracks/metrics` | Track lifecycle and accepted/rejected totals |
| `GET` | `/api/tracks/{object_id}/history` | Ordered accepted observation-time filter history |
| `GET` | `/api/tracks/{object_id}/rejections` | NIS and numerical rejection reasons |
| `GET` | `/api/evaluation` | Evaluation-only truth overlays, RMSE, size coverage and conjunction errors |
| `GET` | `/api/conjunctions` | All event summaries, active first, ordered by severity and TCA |
| `GET` / `PUT` | `/api/conjunctions/config` | Read or replace demo horizon and thresholds |
| `GET` | `/api/conjunctions/metrics` | Active and lifecycle counts |
| `GET` | `/api/conjunctions/{event_id}` | Pair geometry, TCA, covariance, reasons and distance curve |
| `GET` | `/api/conjunctions/{event_id}/history` | Severity revisions and state transitions |
| `POST` | `/api/conjunctions/{event_id}/ack` | Acknowledge an active event |
| `GET` | `/api/sizes`, `/api/sizes/{object_id}` | Delivered-evidence debris size ranges |
| `GET` | `/api/mission/evidence` | Tracking, link, size and conjunction summary; optional `include_evaluation=true` |
| `GET` | `/api/mission/metrics.csv` | CSV metrics export; optional evaluation fields |
| `GET` | `/api/incidents/{event_id}/evidence.json` | JSON incident evidence and revisions |
| `GET` | `/api/incidents/{event_id}/report` | Printable HTML incident report |

`PUT /api/link/config` accepts the complete JSON configuration below (defaults shown):

```json
{"latency_ms":0,"jitter_ms":0,"packet_loss_rate":0,"duplicate_rate":0,"recovery_rate_per_s":20,"max_queue_size":500}
```

Loss and duplicate rates are fractions from 0 to 1. Latency and jitter are wall-clock milliseconds. Recovery rate is observations per wall-clock second. The snapshot has typed `Scenario`, `SpaceObject`, `SimulationClock`, `Observation`, measured `StateVector`, `LinkStatus`, `TrackSummary` and active conjunction summaries. Its observations and tracks can contain fewer than ten entries when packets have not arrived. Sequence numbers and `observationId` belong to the internal wire envelope. The old `/api/observation` response keeps its original fields.

## Start locally

Use two terminals from the repository root. Python 3.11+ and Node.js 20+ are required.

**Backend**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e './services/api[test]'
.venv/bin/uvicorn app.main:app --app-dir services/api --reload --port 8000
```

**Frontend**

```bash
cd apps/web
npm install
npm run dev
```

Open [http://localhost:3000](http://localhost:3000). The API and interactive docs are at [http://localhost:8000/api/scenario](http://localhost:8000/api/scenario) and [http://localhost:8000/docs](http://localhost:8000/docs). Set the same `DEMO_CONTROL_TOKEN` in both process environments, then enter it in the dashboard's **Operator token** field to unlock controls. For a different backend port, set `NEXT_PUBLIC_API_BASE_URL` for browser reads and `API_INTERNAL_URL` for the Next.js control proxy before starting the frontend.

## Checks

```bash
.venv/bin/python -m pytest -q services/api/tests
cd apps/web && npm run typecheck && npm run build
```

Browser QA should cover all ten markers and list entries, category styles, object selection, clock and scenario controls, all four link modes, track lifecycle, alert ordering/selection/acknowledgement, pair focus, TCA marker and distance chart, uncertainty and stale effects during outage/recovery, evaluation overlays and RMSE, desktop/mobile layout, overflow and console errors. The backend test extra uses `httpx2` so Starlette's TestClient follows its supported path without a deprecation warning.

## Presenter replay

**Run demo** resets the scenario, link, tracker, size evidence and alerts through existing control routes, then starts the clock. The browser advances through Track acquisition (0–120 simulated seconds), Degraded link (120–210), Outage (210–300), Store-and-forward recovery (from 300 until the queue drains and at least 390 seconds), Risk escalation, Critical encounter, then an evidence hold pinned to **570 simulated seconds** (00:09:30 UTC). Phase boundaries are triggered by the current server clock at the next browser poll; exact wall transition instants can vary with polling and network scheduling. The existing Start route accepts optional `stop_at_sim_s=570`; the server clock caps itself before further observations or contact timestamps are ingested. The calibrated 600-second true TCA and all risk thresholds are unchanged. The run takes about 19 seconds at the default 30× time scale.

Pause, Resume, Restart and Exit operate on the same scenario APIs; Exit pauses and returns control to the ordinary dashboard. Narration cues are optional on-screen text. Sound is **muted by default**; the first Critical event can play one short, low-volume tone if unmuted. Its brief border effect obeys `prefers-reduced-motion`. Presenter controls are native buttons. The skip link, focus outlines, textual risk bands, stale labels and textual chart summaries support keyboard and non-colour use. The browser preserves its last valid ground snapshot during disconnection and retries every second; a complete scenario, communication event, configuration and mission-evidence refresh restores the live state. A failed companion response is shown as an error while retaining the last successful data.

## Configuration and deployment

Copy `.env.example` to `.env` for Docker Compose and replace the token placeholder with a new random value, for example `python3 -c 'import secrets; print(secrets.token_hex(32))'`. Keep `.env` out of Git. Give the **same** `DEMO_CONTROL_TOKEN` to the API and Next.js **runtime** as server-only secrets. The browser asks the presenter to enter the token once over HTTPS; Next.js sets a four-hour HttpOnly, SameSite=Strict cookie and forwards only allowlisted writes with a bearer token. The token is never a `NEXT_PUBLIC_*` variable or Docker build argument. Direct API writes without the bearer token return structured `401`; an unconfigured API rejects all writes with `503`. This protects the actual routes `/api/scenario/{start,pause,reset}`, `/api/link/control`, `/api/link/config`, `/api/conjunctions/config` and `/api/conjunctions/{event_id}/ack`. There are no standalone `/api/link/state`, `/api/link/configure` or `/api/presenter/*` routes.

The API reads `SCENARIO_SEED` (default `2402`), `SCENARIO_OBJECT_COUNT` (`10` or `50`), `SCENARIO_TIME_SCALE` (default `30`), `CORS_ORIGINS` (explicit frontend origins), `ENABLE_EVALUATION_MODE` (`false` publicly), `API_REPLICA_COUNT=1`, `LOG_LEVEL=INFO` and `DEMO_CONTROL_TOKEN`. The legacy `EVALUATION_MODE` name remains supported when the new name is absent. `NEXT_PUBLIC_API_BASE_URL` and `NEXT_PUBLIC_EVALUATION_MODE` are **frontend build-time** variables; use the public HTTPS API origin and `false`. `API_INTERNAL_URL` and `DEMO_CONTROL_TOKEN` are **Next.js runtime** variables; the internal URL must reach the API from the Next.js host. Set CORS to the exact public frontend origin. The API rejects evaluation routes and opt-in exports with `403` when disabled. Scenario state is in memory: set the deployment platform to exactly **one API replica**; `API_REPLICA_COUNT=1` validates intent but does not itself configure a platform's replica count.

```bash
./scripts/dev.sh
./scripts/test.sh
./scripts/verify.sh                 # requires a running API on :8000
python3 scripts/benchmark.py --url http://127.0.0.1:8000 --samples 30 --objects 10
python3 scripts/stability.py --url http://127.0.0.1:8000 --minutes 15
docker compose up --build
python3 scripts/public_smoke.py --api https://api-domain --web https://frontend-domain --controls
```

For the stress preset, start a separate API with `SCENARIO_OBJECT_COUNT=50`, then run the benchmark with `--objects 50`. It keeps `SAT-01` and `SHARD-09` plus 48 ordinary debris objects; the standard run remains ten objects. The stress preset validates count and rendering capacity, not scientific scaling accuracy. `/healthz` reports process liveness; `/readyz` reports initialized mission-pipeline readiness. Docker builds the API from Python 3.12 and the frontend from Node 22 with Next.js standalone output. The Compose stack is for local verification; separate production hosts should build the two Dockerfiles independently, assign public HTTPS origins, configure CORS, and probe `/readyz`. The simulator, queues and alert history are currently **in memory per API process**: deploy one API replica, or add shared state before horizontal scaling. Restarting the API starts a fresh scenario.

### Offline/local fallback

No external telemetry, database or map service is required at runtime. Earth textures are bundled locally. Without Docker, install Python 3.11+, Node 20+ and dependencies as in **Start locally**, then run the two processes or `./scripts/dev.sh`. If the API is unavailable, the dashboard keeps its last valid snapshot and labels it disconnected; after an API restart, use **Run demo** or **Reset** for a reproducible epoch. A fresh browser load still needs the local API to populate the dashboard.

## Verification and known limits

`./scripts/test.sh` runs backend tests, frontend type checking and a production build; `.github/workflows/verify.yml` repeats those checks on push and pull request. Browser acceptance covers all presenter phases, three consecutive replays, manual pause/resume/restart/exit, normal/degraded/outage/recovery states, desktop/mobile overflow, keyboard navigation, reduced-motion CSS and A4 incident print layout. HTTP benchmarks report snapshot mean/p50/p95/max latency; the 15-minute stability script checks both readiness and snapshots every two seconds. See the final evidence table below for results from the current machine.

| Check | Reproduction | Result |
| --- | --- | --- |
| Backend | `.venv/bin/python -m pytest -q services/api/tests` | 52 passed, 0 pytest warnings after release hardening |
| Frontend | `cd apps/web && npm run typecheck && npm run build` | Both passed; static dashboard and icons plus two server control routes |
| CI-equivalent local | `API_URL=http://127.0.0.1:8010 ./scripts/verify.sh` | Passed; 20 standard snapshot requests: mean 3.78 ms, p50 3.29 ms, p95 4.66 ms, max 13.68 ms |
| Standard globe | Chrome desktop and 390 px mobile, 10 objects | All 10 listed and rendered; about 100 FPS on the QA machine; no horizontal overflow |
| Stress snapshot | 50-object API, 30 requests | Mean 7.10 ms, p50 4.57 ms, p95 5.03 ms, max 79.63 ms |
| Stress globe | Chrome desktop and 390 px mobile, 50 objects | All 50 listed and rendered; about 99–100 FPS on the QA machine; no horizontal overflow |
| Stability | `python3 scripts/stability.py --minutes 15` | Two 900.01 s runs: 448/450 cycles, 896/900 requests, 0 failures in each |
| Presenter | Run demo, then Restart twice | 3/3 reached Critical, UP link and evidence hold at 00:09:30 UTC |
| Reconnection | Stop and restart local API container | Last valid ten-object Critical view held; fresh API snapshot and evidence automatically restored |
| Keyboard and print | Tab/Enter skip navigation; Chrome A4 print preview | Skip link focused the controls; report preview had 2 readable pages |
| Docker | `docker-compose up --build -d` with a local test token on ports 8020/3020 | API healthy; both icons HTTP 200 on both hosts; evaluation HTTP 403; unauthenticated controls HTTP 401; authenticated proxy Reset and link changes HTTP 200 |
| Release smoke script | Local production build with `--allow-http --controls` | 17 checks passed: health, readiness, ten objects, icons on both hosts, evaluation guard, unauthorized writes, operator login, authenticated Reset and logout |

Measured on the local Chrome/Colima QA machine on 21 December 2026. Browser FPS and HTTP latency depend on hardware, concurrent work and polling cadence; they are observations, not service-level guarantees. In the earlier third presenter replay, observation-to-ground age mean/p50/p95 was **1030.84/254.04/3254.51 ms**; transport p50/p95 was **0.00/999.55 ms**; recovery age p50/p95 was **2253.91/4254.52 ms**. The outage lasted **2.99 wall seconds**, recovery took **3.99 wall seconds**, and peak queue depth was **37**. In the release-hardening local replay, recovery took **3.00 wall seconds** with peak queue **34**. A 0 ms transport median reflects the normal preset's configured zero-latency baseline; observation age and outage duration are reported separately so it cannot be mistaken for end-to-end communication time. The local Docker build reports a `buildx` plugin fallback warning and pip's root-user warning; both images build and start successfully.

The orbital motion, optical response and risk labels are **synthetic demonstrations**, not operational navigation or collision probabilities. No maneuver execution exists. Browser polling rather than WebSockets means link-phase wall timing and alert presentation can vary by one poll. Raw observations and all scenario state are volatile. The 50-object preset raises CPU and WebGL load; benchmark it on the intended presentation device. SQLite/PostgreSQL persistence, multi-replica coordination and operational alerting remain future work. Bearer-token access is suitable for a controlled hackathon demo, not a full multiuser identity system.

## Public release gate

Deploy the separate Next.js and FastAPI hosts under the owner's personal accounts. Run `scripts/public_smoke.py` with the public HTTPS origins and `DEMO_CONTROL_TOKEN` in the process environment; `--controls` logs in through the Next.js proxy, resets the live scenario and logs out. Then verify Run Demo reaches Critical; outage recovers to UP; Mission Evidence, JSON/CSV downloads and A4 report print work; and Reset reproduces the same seed. Repeat on desktop and mobile, then record the public URL and final screenshots/video. Only after this public smoke test create and push the annotated `v0.1.0` tag and publish the GitHub release. The release should include the project summary, [architecture image](docs/architecture.svg), desktop/mobile screenshots, demo video, public URL, setup steps, evidence table and simulation disclaimer.

### Five-minute presentation

| Time | Scene | Evidence to show |
| --- | --- | --- |
| 0:00–0:30 | Problem | “Space-debris observations are noisy, delayed and sometimes completely unavailable.” |
| 0:30–1:10 | Normal tracking | Ten objects, noisy measurements, filtered tracks and uncertainty. |
| 1:10–2:00 | Communication failure | Outage, frozen ground data, growing queue and uncertainty. |
| 2:00–2:40 | Recovery | Approximately 40 buffered observations draining; tracks correct and uncertainty falls. |
| 2:40–3:40 | Conjunction warning | Medium → High → Critical; pair focus, TCA, 1 km true miss and risk evidence. |
| 3:40–4:25 | Technical proof | Reference evaluation: 14.18 km raw RMSE, 6.45 km filtered RMSE, 54.49% improvement, 540 s detection lead, 0.49–1.16 m size interval covering hidden 0.8 m. Local release replay queue recovery was 3.00 s; recheck live figures before speaking. |
| 4:25–5:00 | Report and conclusion | Open the incident report. “Orbital Sentinel tracks uncertainty, survives communication failure and explains why an encounter deserves attention.” |

The editable [seven-slide pitch deck](docs/Orbital-Sentinel-Pitch-v0.1.0.pptx) follows this sequence. Its orbit graphic is illustrative; show the live dashboard for product evidence.

Local production-build captures: [desktop presenter](docs/screenshots/local-presenter-desktop.png), [outage](docs/screenshots/local-outage-desktop.png), [Critical](docs/screenshots/local-critical-desktop.png), and [mobile Critical](docs/screenshots/local-critical-mobile.png). Public deployment screenshots remain a release gate.

## Licence

No open-source licence has been selected by the repository owner. Until one is added, the repository is **not licensed for third-party reuse**. Choose a licence before inviting external reuse or contributions. Earth image sources are credited below.

The viewport uses the supplied [Earth image](apps/web/public/textures/earth-reference.png) as a fixed backdrop, with the estimated ground tracks rendered in 3D. The earlier NASA Scientific Visualization Studio [cloud-covered Earth](https://science.nasa.gov/svs/equirectangular-projected-earth-for-largest/) and [Blue Marble mosaic](https://science.nasa.gov/svs/blue-marble-a-seamless-image-mosaic-of-the-earth-wms/) are bundled with the [day](https://threejs.org/examples/textures/planets/earth_atmos_2048.jpg) and [night lights](https://threejs.org/examples/textures/planets/earth_lights_2048.png) textures. Visual reference: [`docs/design/mission-control-concept.png`](docs/design/mission-control-concept.png).
