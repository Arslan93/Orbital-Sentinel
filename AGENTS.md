# Orbital Sentinel contributor rules

## Architecture

- `services/api/app/models.py` defines typed scenario, observation, wire-envelope and link contracts.
- `services/api/app/simulation.py` owns seeded scenario construction, private orbital truth, clock transitions and noisy observation generation. Keep it independent of FastAPI and delivery.
- `services/api/app/communication.py` owns the observation path: simulator → onboard queue → link emulator → ground ingestion. No API route or frontend code may bypass it.
- `services/api/app/tracker.py` may consume only envelopes accepted by `GroundIngestion`. It must not import the simulator or read truth. Replay late observations in observation-time and sequence-number order.
- `services/api/app/evaluation.py` is the sole truth reader outside the simulator. Keep truth and raw-versus-filtered RMSE in the explicit evaluation API, never in regular scenario, track, link or legacy responses.
- `services/api/app/conjunction.py` may consume only track estimates, covariance and object kind metadata. It must not import the simulator, read truth or raw observations, or call ground ingestion. The evaluator may separately compare predictions with truth.
- `services/api/app/size.py` may consume only validated delivered brightness and measured range evidence. It must not import the simulator or read private diameter/reflectivity. `evaluation.py` alone may compare the resulting interval to truth.
- `services/api/app/reporting.py` renders incident HTML and CSV from ground mission evidence. Evaluation fields are opt-in only.
- `services/api/app/main.py` exposes ground snapshots, link APIs and scenario controls. Keep `/api/observation` compatible with Milestone 1 but source it only from ground ingestion.
- `services/api/app/settings.py` validates environment configuration at process startup. Explicit CORS origins and server-side evaluation gating must remain independent of the browser's display toggle.
- `services/api/app/main.py` must require the configured `DEMO_CONTROL_TOKEN` bearer token on every POST/PUT control route. The API fails closed when no token is configured; all GET routes remain read-only. Protect any future control route before exposing it.
- `apps/web/app/api/control` owns the same-origin operator session and strict allowlist proxy. Keep the token in Next.js runtime only, never in `NEXT_PUBLIC_*`, a build argument, local storage, repository files or a client response. Browser controls must call the proxy, not the API directly. Use an HttpOnly cookie and origin checks for cookie-backed writes.
- `apps/web/lib/scenario.ts` mirrors the public ground API. The globe renders estimated track positions. Raw measurement and truth markers require an explicit evaluation toggle.
- The frontend alert rail orders active events by severity and TCA. Pair focus, trajectories, TCA/miss marker and distance chart must all use conjunction evidence from track estimates.
- Keep scenario controls idempotent. Reset must return the same paused epoch snapshot and fresh communication baseline for a given seed.
- Presenter mode is a browser controller over existing scenario and link routes. Its Start request may set `stop_at_sim_s=570`; the server clock must cap before later ground ingestion, contact timestamps or alert revisions. Ordinary Start/Pause retain current-time behavior. Keep the 600-second true TCA and all calibrated thresholds unchanged.
- Browser polling must retain the last valid ground snapshot on API failures. Reconnection must refresh scenario, communication events, conjunction configuration and mission evidence before declaring the view live. Never show stale data as live.

## Units and time

- Use kilometres (`*_km`) for position and kilometres per second (`*_km_s`) for velocity in code, schemas and UI.
- Use timezone-aware UTC datetimes in Python and UTC ISO 8601 strings over HTTP. Keep the fixed scenario epoch explicit.
- `SimulationClock.speed` is simulated seconds per wall-clock second. Observation ticks are indexed by simulated time; link latency and jitter are wall-clock milliseconds, and recovery rate is observations per wall-clock second.
- Communication observation-to-ground age is monotonic wall time from the exact observation tick to accepted ingestion. Transport delay is transmit-to-accept time. Recovery age includes only recovery-sent packets; outage duration is wall time in DOWN. A zero transport median is valid only for the ideal zero-latency emulator and must be labelled that way.
- Kalman state is `[position_km(3), velocity_km_s(3)]`; covariance blocks use km², km·km/s and (km/s)². Filter time steps, data age and lifecycle thresholds are simulated seconds.

## Truth separation and determinism

- Keep orbit parameters, calibrated flyby parameters and propagated true `StateVector`s private in the simulator. Do not add truth or initial-state fields to regular `Scenario`, `SpaceObject`, `Observation`, snapshot, track or link responses. The explicit evaluation API is the sole exception.
- Keep true debris diameter and reflectivity private in the simulator; expose them only through explicit evaluator output. Public observations may carry normalized noisy brightness, signal sigma, measured range and range sigma. Never calculate a size estimate from simulator truth.
- Each observation receives a stable `observationId` and increasing sequence number before entering the bounded onboard queue. Public raw observations contain noisy measured state only. The globe must use `track.estimated_state.position_km` derived from ground-ingested observations.
- `DOWN` prevents transmissions and delivery, while ground samples remain visible and age. `RECOVERING` releases packets at the configured rate and becomes `UP` only when queue and in-flight packets drain.
- Ground ingestion validates the typed envelope, canonical ID and allowed object, rejects repeated IDs and never regresses an object's latest sample.
- A full queue evicts its oldest packet and records a drop. Communication metrics and events come from the communication layer.
- Derive measurement noise from scenario seed, object index and observation tick. Derive link loss, jitter and duplication from scenario seed and packet sequence. Avoid process-global random state.
- Use an injectable monotonic source for clock and link tests; do not rely on sleep or wall-clock UTC to test deterministic behavior.

## Filter and lifecycle invariants

- Predict with `F=[[I, ΔtI],[0,I]]` and nonzero white-acceleration `Q=σₐ²[[Δt⁴/4 I,Δt³/2 I],[Δt³/2 I,Δt² I]]`, where `σₐ=0.01 km/s²`. Use observation noise to form `R=diag(σposition²×3,σvelocity²×3)`.
- Update at `observation.observed_at_utc` with residual `y=z−Hx⁻`, `S=HP⁻Hᵀ+R`, `NIS=yᵀS⁻¹y` and `K=P⁻HᵀS⁻¹`. Reject NIS above 24 and record the reason. Use Joseph covariance `(I−KH)P⁻(I−KH)ᵀ+KRKᵀ`.
- Reject nonfinite measurements, states and covariances, non-symmetric covariance and materially negative eigenvalues. Do not weaken numerical validation to keep a bad track alive.
- First two accepted samples are `TENTATIVE`; the third confirms. More than 60 simulated seconds without an accepted update is `COASTING`; more than 180 is `LOST`. Predict summaries to scenario time without mutating committed observation-time state.
- Reset clears track histories, rejections and metrics and replays the seeded epoch samples through the communication pipeline. Deterministic replay must reproduce estimates, covariance and evaluation metrics.

## Conjunction and alert invariants

- Use protected-versus-debris pairs only after both tracks have three accepted samples. Screen `||r+vt||` on a configurable grid with half-step travel allowance, then refine `t_TCA=clamp(−r·v/(v·v),0,horizon)`. Zero relative speed gives TCA now. Distances are kilometres, speeds km/s and horizon/lead times simulated seconds.
- Propagate both 6×6 covariances to TCA using `F` and `Q`; add their 3×3 position blocks. Compute largest-axis σ and regularized normalized miss without division by zero or nonfinite results.
- The seeded shard flyby uses `r₀ = missVector − v_rel × 600 s`, `v_rel=(0.2,0,0) km/s` and perpendicular `missVector=(0,1,0) km`. True TCA is 600 s and true miss is 1 km. Keep these values private to simulation and evaluation. Ordinary debris remains on seeded circular paths.
- A pair whose **nominal** refined miss exceeds the configurable 30 km broad screen has no active warning, regardless of kind or covariance. Apply demo guarded miss `max(0, miss−min(kσ, allowance_cap))` with defaults `k=2`, `allowance_cap=2 km`. CRITICAL requires guarded miss≤5 km and TCA lead≤120 s; HIGH requires guarded miss≤15 km and lead≤330 s; MEDIUM/warning requires guarded miss≤20 km; otherwise LOW. Kind metadata selects protected-versus-debris pairs and styling, never severity. Never call the band an operational collision probability.
- Conjunction covariance propagation uses the same `F P Fᵀ + Q` form with separately configurable forecast acceleration sigma `0.00001 km/s²`. Keep the Kalman update model at `0.01 km/s²`; explain the forecast assumption and report the full combined σ even though the risk allowance is capped.
- Keep pair event IDs stable, deduplicate repeated assessments, record severity changes and state transitions, and retain `OPEN`, `MONITORING`, `ACKNOWLEDGED`, `CLEARED`, `PASSED` semantics. A severity increase reopens an acknowledged alert; reset clears event state and restores defaults.
- The default calibrated event must give an interior true minimum at 600 s, finite evaluation errors and first Medium/High/Critical assessments at 60/300/510 simulated seconds on a 30-second assessment cadence under normal delivery. Evaluation-only TCA/miss errors and truth lead time remain `null` for any other event whose true minimum lies on a horizon boundary.

## Size and mission evidence invariants

- Optical response is `signal = 10,000 × reflectivity × diameter_m² / range_km²`. Seed signal/range noise independently from positional noise. Require finite nonnegative signal, positive uncertainties and positive measured range in the wire schema.
- Invert delivered evidence with reflectivity bounds 0.2–0.8 and ±2σ signal/range bounds. Median lower and upper endpoints combine samples deterministically. Include count, assumptions, last-observation age and stale flag. Reset clears size evidence.
- End-to-end delay metrics use delivery scenario time minus observed tick time converted to wall milliseconds; include mean, p50 and p95, peak retained queue depth after dispatch and measured recovery duration. Accepted track history supplies uncertainty history.
- Default mission evidence, JSON incident evidence, CSV metrics and printable HTML exclude evaluation and private truth. `include_evaluation=true` is the explicit exception. No size estimate may alter conjunction severity. Reports contain no maneuver advice.
- `ENABLE_EVALUATION_MODE=false` must reject `/api/evaluation` and all `include_evaluation=true` requests, even when a caller bypasses the frontend. `NEXT_PUBLIC_EVALUATION_MODE` is presentation only; public deployment must set both switches to false.
- The standard scenario is 10 objects. The `SCENARIO_OBJECT_COUNT=50` stress preset adds ordinary debris while preserving SAT-01/SHARD-09 geometry, private photometry, IDs and truth separation. Do not use stress configuration as a new scientific calibration.
- Docker and separate-host deployment use one stateful API process. `API_REPLICA_COUNT=1` validates configuration, and the hosting platform must also have exactly one API replica. No shared persistence or multi-replica coordination exists. Health and readiness endpoints reveal no simulator truth.

## Required checks

- Run `.venv/bin/python -m pytest -q services/api/tests` for earlier milestones plus analytic scenario geometry, interior true TCA, broad-screen exclusion, styling-independent severity, lead-gated boundaries, convergence, finite evaluation metrics, outage/recovery, event states, deduplication, revisions, reset/replay, truth isolation and APIs. Keep `httpx2` in test dependencies for Starlette TestClient.
- Include size inversion, uncertainty bounds, invalid inputs, robust combination, delivered-only evidence, interval coverage, summary metrics, export schemas and report privacy in the backend suite. Inspect print preview on desktop and mobile QA for export controls.
- Run `npm run typecheck` and `npm run build` from `apps/web` after frontend changes.
- For UI changes, inspect desktop and mobile widths. Check ten objects and markers, alert rail ordering/selection, evidence, acknowledgement, pair camera focus, trajectories, TCA marker, distance chart, thresholds, stale/uncertainty effects, evaluation toggle, console health and overflow.
- For Milestone 7, test settings validation, disabled-evaluation guards, structured errors, exact presenter hold, 50-object reset/count, separated delay metrics and zero-latency semantics. Run `./scripts/test.sh`, a 15-minute readiness/snapshot stability check, standard and stress benchmarks, Docker build/start when the runtime is available, three presenter replays, keyboard/reduced-motion QA and A4 report preview. Record exact results in README.
- For release hardening, test every write endpoint without a token, with a wrong token and with a valid token; test fail-closed unconfigured state, proxy allowlisting, operator login/logout, same-origin behavior, and favicon paths on both hosts. Public smoke testing precedes the release tag.

## Scope

Milestone 7 adds presenter and deployment readiness. Do not add maneuver execution or claim operational collision probability. Do not modify calibrated geometry or risk thresholds without a failing correctness test.
