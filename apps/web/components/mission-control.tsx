"use client";

import dynamic from "next/dynamic";
import { useEffect, useRef, useState } from "react";
import { AlertRail, RiskEvidencePanel } from "./conjunction-alerts";
import { MissionEvidencePanel } from "./mission-evidence";
import { MissionTimeline } from "./mission-timeline";
import { EncounterOverview } from "./encounter-overview";
import {
  acknowledgeConjunction,
  controlLink,
  controlScenario,
  getConjunctionConfig,
  getConjunctions,
  getConjunctionDetail,
  getConjunctionHistory,
  getEvaluation,
  getLinkEvents,
  getMissionEvidence,
  getScenario,
  exportUrl,
  type CommunicationEvent,
  type ConjunctionConfig,
  type ConjunctionDetail,
  type ConjunctionHistory,
  type ConjunctionSummary,
  type EvaluationSnapshot,
  type LinkMode,
  type MissionEvidence,
  type Observation,
  type ScenarioAction,
  type ScenarioSnapshot,
  type SpaceObject,
  type TrackSummary,
} from "@/lib/scenario";

const GlobeScene = dynamic(() => import("./globe-scene").then((module) => module.GlobeScene), {
  ssr: false,
  loading: () => <div className="scene-loading">INITIALIZING ORBIT VIEW</div>,
});

const EMPTY_OBJECTS: SpaceObject[] = [];
const EMPTY_OBSERVATIONS: Observation[] = [];
const EMPTY_TRACKS: TrackSummary[] = [];
const axes = ["x", "y", "z"] as const;
const positionFormat = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const velocityFormat = new Intl.NumberFormat("en-US", { minimumFractionDigits: 4, maximumFractionDigits: 4 });
const presenterPhases = [
  { name: "TRACK ACQUISITION", cue: "Watch ten ground tracks confirm and the first warning appear." },
  { name: "DEGRADED LINK", cue: "The link adds delay and loss while the tracker keeps estimating." },
  { name: "OUTAGE", cue: "Ground data freezes; the onboard queue grows and uncertainty rises." },
  { name: "STORE-AND-FORWARD", cue: "Buffered observations return in sequence during recovery." },
  { name: "RISK ESCALATION", cue: "The calibrated pair approaches the High and Critical lead gates." },
  { name: "CRITICAL ENCOUNTER", cue: "Inspect TCA, miss distance, uncertainty and size evidence." },
  { name: "EVIDENCE HOLD", cue: "The clock is paused for the incident report and exports." },
] as const;
type ConnectionState = "loading" | "live" | "disconnected" | "error";

function formatUtc(iso: string | undefined): string {
  if (!iso) return "—";
  return `${new Date(iso).toISOString().slice(0, 19).replace("T", " ")} UTC`;
}

function VectorTable({
  values,
  velocity = false,
}: {
  values: [number, number, number] | undefined;
  velocity?: boolean;
}) {
  const formatter = velocity ? velocityFormat : positionFormat;
  return (
    <div className="coordinate-table">
      {axes.map((axis, index) => (
        <div className="coordinate-row" key={axis}>
          <span>{velocity ? `v${axis}` : axis}</span>
          <strong>{values ? formatter.format(values[index]) : "—"}</strong>
        </div>
      ))}
    </div>
  );
}

export function MissionControl() {
  const [snapshot, setSnapshot] = useState<ScenarioSnapshot | null>(null);
  const [selectedId, setSelectedId] = useState("SAT-01");
  const [connected, setConnected] = useState(false);
  const [connectionState, setConnectionState] = useState<ConnectionState>("loading");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [retryToken, setRetryToken] = useState(0);
  const [presenter, setPresenter] = useState({ active: false, paused: false, phase: 0 });
  const [cuesEnabled, setCuesEnabled] = useState(true);
  const [muted, setMuted] = useState(true);
  const [criticalPulse, setCriticalPulse] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [operatorAuthorized, setOperatorAuthorized] = useState(false);
  const [operatorToken, setOperatorToken] = useState("");
  const [operatorError, setOperatorError] = useState<string | null>(null);
  const [operatorBusy, setOperatorBusy] = useState(false);
  const [events, setEvents] = useState<CommunicationEvent[]>([]);
  const [evaluationEnabled, setEvaluationEnabled] = useState(false);
  const [evaluation, setEvaluation] = useState<EvaluationSnapshot | null>(null);
  const [missionEvidence, setMissionEvidence] = useState<MissionEvidence | null>(null);
  const [conjunctionConfig, setConjunctionConfig] = useState<ConjunctionConfig | null>(null);
  const [conjunctions, setConjunctions] = useState<ConjunctionSummary[]>([]);
  const [conjunctionDetail, setConjunctionDetail] = useState<ConjunctionDetail | null>(null);
  const [conjunctionHistory, setConjunctionHistory] = useState<ConjunctionHistory | null>(null);
  const [selectedEventId, setSelectedEventId] = useState<string | null>(null);
  const pollingController = useRef<AbortController | null>(null);
  const controlController = useRef<AbortController | null>(null);
  const requestGeneration = useRef(0);
  const mutating = useRef(false);
  const hasSnapshot = useRef(false);
  const presenterTransitioning = useRef(false);
  const criticalSeen = useRef(false);
  const audioContext = useRef<AudioContext | null>(null);

  useEffect(() => {
    void fetch("/api/control/session", { cache: "no-store" })
      .then((response) => response.json())
      .then((data: { authenticated?: boolean }) => setOperatorAuthorized(data.authenticated === true))
      .catch(() => setOperatorAuthorized(false));
  }, []);

  async function unlockControls(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setOperatorBusy(true);
    setOperatorError(null);
    try {
      const response = await fetch("/api/control/session", {
        method: "POST", cache: "no-store", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token: operatorToken }),
      });
      if (!response.ok) throw new Error(response.status === 401 ? "Invalid operator token" : `Operator access returned ${response.status}`);
      setOperatorAuthorized(true);
      setOperatorToken("");
    } catch (error) {
      setOperatorError(error instanceof Error ? error.message : "Operator access unavailable");
    } finally {
      setOperatorBusy(false);
    }
  }

  async function lockControls() {
    await fetch("/api/control/session", { method: "DELETE", cache: "no-store" });
    setOperatorAuthorized(false);
    setPresenter({ active: false, paused: false, phase: 0 });
  }

  useEffect(() => {
    let mounted = true;

    async function poll() {
      if (mutating.current || pollingController.current) return;
      const controller = new AbortController();
      const generation = requestGeneration.current;
      pollingController.current = controller;
      try {
        const next = await getScenario(controller.signal);
        const [nextEvents, nextEvaluation, nextConfig, nextMissionEvidence, nextConjunctions] = await Promise.allSettled([
          getLinkEvents(controller.signal),
          evaluationEnabled ? getEvaluation(controller.signal) : Promise.resolve(null),
          getConjunctionConfig(controller.signal),
          getMissionEvidence(evaluationEnabled, controller.signal),
          getConjunctions(controller.signal),
        ]);
        if (mounted && generation === requestGeneration.current) {
          setSnapshot(next);
          hasSnapshot.current = true;
          setConnected(true);
          if (nextEvents.status === "fulfilled") setEvents(nextEvents.value);
          if (nextEvaluation.status === "fulfilled") setEvaluation(nextEvaluation.value);
          if (nextConfig.status === "fulfilled") setConjunctionConfig(nextConfig.value);
          if (nextMissionEvidence.status === "fulfilled") setMissionEvidence(nextMissionEvidence.value);
          if (nextConjunctions.status === "fulfilled") setConjunctions(nextConjunctions.value);
          const failed = [nextEvents, nextEvaluation, nextConfig, nextMissionEvidence, nextConjunctions].some((result) => result.status === "rejected");
          setConnectionState(failed ? "error" : "live");
          setErrorMessage(failed ? "Some evidence failed to resynchronize; retrying automatically." : null);
        }
      } catch (error) {
        if (mounted && generation === requestGeneration.current) {
          setConnected(false);
          setConnectionState(hasSnapshot.current ? "disconnected" : "error");
          setErrorMessage(error instanceof Error ? error.message : "Scenario API unavailable");
        }
      } finally {
        if (pollingController.current === controller) pollingController.current = null;
      }
    }

    void poll();
    const interval = window.setInterval(() => void poll(), 1000);
    return () => {
      mounted = false;
      window.clearInterval(interval);
      pollingController.current?.abort();
      controlController.current?.abort();
    };
  }, [evaluationEnabled, retryToken]);

  const activeConjunctions = snapshot?.active_conjunctions ?? [];
  const archivedConjunctions = conjunctions
    .filter((event) => !activeConjunctions.some((active) => active.event_id === event.event_id))
    .filter((event) => event.state === "CLEARED" || event.state === "PASSED")
    .sort((left, right) => new Date(right.tca_utc).getTime() - new Date(left.tca_utc).getTime());
  const allConjunctions = [...activeConjunctions, ...archivedConjunctions];
  const activeEventId = allConjunctions.some((event) => event.event_id === selectedEventId)
    ? selectedEventId
    : allConjunctions[0]?.event_id ?? null;

  useEffect(() => {
    if (!activeEventId) {
      setConjunctionDetail(null);
      setConjunctionHistory(null);
      return;
    }
    let mounted = true;
    const controller = new AbortController();
    async function pollDetail() {
      try {
        const [detail, history] = await Promise.all([
          getConjunctionDetail(activeEventId!, controller.signal),
          getConjunctionHistory(activeEventId!, controller.signal),
        ]);
        if (mounted) {
          setConjunctionDetail(detail);
          setConjunctionHistory(history);
        }
      } catch {
        // Keep the last valid pair evidence visible while the API reconnects.
      }
    }
    void pollDetail();
    const interval = window.setInterval(() => void pollDetail(), 1000);
    return () => {
      mounted = false;
      window.clearInterval(interval);
      controller.abort();
    };
  }, [activeEventId]);

  async function runMutation(
    label: string,
    execute: (signal: AbortSignal) => Promise<ScenarioSnapshot>,
  ): Promise<boolean> {
    if (mutating.current) return false;
    mutating.current = true;
    requestGeneration.current += 1;
    pollingController.current?.abort();
    const controller = new AbortController();
    controlController.current = controller;
    setBusy(label);
    try {
      const next = await execute(controller.signal);
      setSnapshot(next);
      hasSnapshot.current = true;
      setConnected(true);
      setConnectionState("live");
      setErrorMessage(null);
      if (label === "reset") {
        setEvaluation(null);
        setMissionEvidence(null);
      }
      if (label === "reset") {
        setSelectedEventId(null);
        setConjunctionDetail(null);
        setConjunctionHistory(null);
        setConjunctions([]);
      }
      try {
        setEvents(await getLinkEvents(controller.signal));
      } catch {
        // Control succeeded even if event history is temporarily unavailable.
      }
      try {
        setConjunctions(await getConjunctions(controller.signal));
      } catch {
        setConnectionState("error");
        setErrorMessage("The control succeeded. Encounter history is resynchronizing.");
      }
      return true;
    } catch (error) {
      if (!controller.signal.aborted) {
        if (error instanceof Error && error.message.includes("401")) {
          setOperatorAuthorized(false);
          setOperatorError("Operator session expired. Unlock controls again.");
        } else {
          setConnected(false);
          setConnectionState(hasSnapshot.current ? "disconnected" : "error");
        }
        setErrorMessage(error instanceof Error ? error.message : "Control request failed");
      }
      return false;
    } finally {
      if (controlController.current === controller) controlController.current = null;
      mutating.current = false;
      setBusy(null);
    }
  }

  function runControl(action: ScenarioAction) {
    return runMutation(action, (signal) => controlScenario(action, signal));
  }

  function runLinkControl(mode: LinkMode) {
    return runMutation(mode, (signal) => controlLink(mode, signal));
  }

  async function startPresenter() {
    const ok = await runMutation("presenter", async (signal) => {
      await controlScenario("reset", signal);
      return controlScenario("start", signal, 570);
    });
    if (ok) {
      criticalSeen.current = false;
      setCriticalPulse(false);
      setSelectedId("SAT-01");
      setSelectedEventId(null);
      setConjunctionDetail(null);
      setConjunctionHistory(null);
      setConjunctions([]);
      setMissionEvidence(null);
      setEvaluation(null);
      setPresenter({ active: true, paused: false, phase: 0 });
    }
  }

  async function pausePresenter() {
    if (await runControl("pause")) setPresenter((current) => ({ ...current, paused: true }));
  }

  async function resumePresenter() {
    if (await runMutation("presenter-resume", (signal) => controlScenario("start", signal, 570))) {
      setPresenter((current) => ({ ...current, paused: false }));
    }
  }

  async function exitPresenter() {
    if (snapshot?.clock.running && !(await runControl("pause"))) return;
    setPresenter({ active: false, paused: false, phase: 0 });
    setCriticalPulse(false);
  }

  function toggleMute() {
    if (muted && typeof window !== "undefined") {
      audioContext.current ??= new window.AudioContext();
      void audioContext.current.resume();
    }
    setMuted(!muted);
  }

  useEffect(() => {
    if (!presenter.active || presenter.paused || !connected || busy || !snapshot || presenterTransitioning.current) return;
    const elapsed = snapshot.clock.elapsed_sim_seconds;
    if (elapsed >= 570 && !snapshot.clock.running) {
      setPresenter((current) => ({ ...current, paused: true, phase: 6 }));
      return;
    }
    let mode: LinkMode | null = null;
    if (presenter.phase === 0 && elapsed >= 120) mode = "degraded";
    if (presenter.phase === 1 && elapsed >= 210) mode = "outage";
    if (presenter.phase === 2 && elapsed >= 300) mode = "recovery";
    if (mode) {
      presenterTransitioning.current = true;
      void runLinkControl(mode).then((ok) => {
        if (ok) setPresenter((current) => ({ ...current, phase: current.phase + 1 }));
        presenterTransitioning.current = false;
      });
      return;
    }
    if (presenter.phase === 3 && elapsed >= 390 && snapshot.link.state === "UP") {
      setPresenter((current) => ({ ...current, phase: 4 }));
    } else if (presenter.phase === 4 && snapshot.active_conjunctions.some((event) => event.band === "CRITICAL")) {
      setPresenter((current) => ({ ...current, phase: 5 }));
    }
  }, [snapshot, presenter, connected, busy]);

  useEffect(() => {
    if (!presenter.active || criticalSeen.current || !snapshot?.active_conjunctions.some((event) => event.band === "CRITICAL")) return;
    criticalSeen.current = true;
    setCriticalPulse(true);
    window.setTimeout(() => setCriticalPulse(false), 2500);
    if (!muted && audioContext.current?.state === "running") {
      const oscillator = audioContext.current.createOscillator();
      const gain = audioContext.current.createGain();
      oscillator.type = "sine";
      oscillator.frequency.value = 520;
      gain.gain.setValueAtTime(0.035, audioContext.current.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.001, audioContext.current.currentTime + 0.25);
      oscillator.connect(gain).connect(audioContext.current.destination);
      oscillator.start();
      oscillator.stop(audioContext.current.currentTime + 0.25);
    }
  }, [snapshot, presenter.active, muted]);

  function selectConjunction(event: ConjunctionSummary) {
    setSelectedEventId(event.event_id);
    setSelectedId(event.protected_id);
  }

  function acknowledgeSelected() {
    if (!activeEventId) return;
    return runMutation("ack", async (signal) => {
      const detail = await acknowledgeConjunction(activeEventId, signal);
      setConjunctionDetail(detail);
      return getScenario(signal);
    });
  }

  async function downloadExport(path: string, filename: string) {
    const response = await fetch(exportUrl(path, evaluationEnabled), { cache: "no-store" });
    if (!response.ok) return;
    const url = URL.createObjectURL(await response.blob());
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  const objects = snapshot?.scenario.objects ?? EMPTY_OBJECTS;
  const objectPriority = { protected: 0, hazardous: 1, debris: 2 } as const;
  const orderedObjects = [...objects].sort((left, right) =>
    objectPriority[left.kind] - objectPriority[right.kind] || left.object_id.localeCompare(right.object_id)
  );
  const observations = snapshot?.observations ?? EMPTY_OBSERVATIONS;
  const tracks = snapshot?.tracks ?? EMPTY_TRACKS;
  const selectedObject = objects.find((object) => object.object_id === selectedId);
  const selectedObservation = observations.find((item) => item.object_id === selectedId);
  const selectedTrack = tracks.find((item) => item.object_id === selectedId);
  const selectedSize = snapshot?.size_estimates.find((item) => item.object_id === selectedId);
  const selectedEvaluationOverlay = evaluationEnabled
    ? evaluation?.overlays.find((item) => item.object_id === selectedId)
    : undefined;
  const running = snapshot?.clock.running ?? false;
  const link = snapshot?.link;
  const linkState = link?.state ?? "CONNECTING";
  const stale = link?.state === "DOWN" || selectedTrack?.status === "COASTING" ||
    selectedTrack?.status === "LOST" || (link?.data_age_sim_s ?? 0) >= 60;
  const recentEvents = events.slice(-2).reverse();
  const selectedConjunctionDetail =
    conjunctionDetail?.summary.event_id === activeEventId ? conjunctionDetail : null;
  const displayedConjunctions = allConjunctions.map((event) =>
    event.event_id === selectedConjunctionDetail?.summary.event_id
      ? selectedConjunctionDetail.summary
      : event
  );
  const selectedConjunctionEvaluation = evaluationEnabled
    ? evaluation?.conjunctions.events.find((event) => event.event_id === activeEventId)
    : undefined;

  return (
    <main className={`mission-shell min-h-screen ${presenter.active ? "presenter-active" : ""} ${criticalPulse ? "first-critical" : ""}`}>
      <a className="skip-link" href="#mission-controls">Skip to mission controls</a>
      <header className="top-bar" id="mission-controls" tabIndex={-1} aria-label="Scenario clock and controls">
        <div className="brand">
          <svg className="brand-mark" viewBox="0 0 50 50" fill="none" aria-hidden="true">
            <ellipse cx="24" cy="25" rx="21" ry="9" transform="rotate(-35 24 25)" stroke="currentColor" strokeWidth="1.5" />
            <path d="M10 33C12 14 20 4 31 9c7 3 8 12 5 20" stroke="currentColor" strokeWidth="1.5" />
            <circle cx="42" cy="13" r="3" fill="currentColor" />
          </svg>
          <span>ORBITAL SENTINEL</span>
        </div>
        <div className="command-readouts">
          <div><span>SCENARIO</span><strong>SILENT SHARD</strong></div>
          <div className="command-clock"><span>SCENARIO TIME</span><strong>{formatUtc(snapshot?.clock.scenario_time_utc)}</strong></div>
          <span className={`live-badge ${connected ? "is-connected" : ""}`}><span className="status-dot" />{connected ? "LIVE" : "OFFLINE"}</span>
          <span className={`link-badge link-${linkState.toLowerCase()}`}><i />LINK {linkState}</span>
        </div>
        <div className="header-actions">
          <div className="scenario-controls" aria-label="Scenario controls">
            <button type="button" onClick={() => void runControl("start")} disabled={!operatorAuthorized || !snapshot || running || busy !== null || presenter.active}>Start</button>
            <button type="button" onClick={() => void runControl("pause")} disabled={!operatorAuthorized || !snapshot || !running || busy !== null || presenter.active}>Pause</button>
            <button type="button" onClick={() => void runControl("reset")} disabled={!operatorAuthorized || !snapshot || busy !== null || presenter.active}>Reset</button>
          </div>
          {!presenter.active ? <button type="button" onClick={() => void startPresenter()} disabled={!operatorAuthorized || !snapshot || busy !== null || !connected}>Run demo</button> : <>
            <button type="button" onClick={() => void pausePresenter()} disabled={presenter.paused || busy !== null || !connected}>Pause demo</button>
            <button type="button" onClick={() => void resumePresenter()} disabled={!presenter.paused || presenter.phase === 6 || busy !== null || !connected}>Resume</button>
            <button type="button" onClick={() => void startPresenter()} disabled={busy !== null || !connected}>Restart</button>
            <button type="button" onClick={() => void exitPresenter()} disabled={busy !== null}>Exit</button>
          </>}
          <button type="button" className="icon-control" aria-label={muted ? "Enable presenter sound" : "Mute presenter sound"} aria-pressed={!muted} onClick={toggleMute}>{muted ? "SOUND OFF" : "SOUND ON"}</button>
        </div>
      </header>

      <section className="presenter-panel" aria-label="Presenter mode">
        <div className="presenter-heading"><span>PRESENTER MODE</span><strong aria-live="polite">{presenter.active ? presenterPhases[presenter.phase].name : running ? "MANUAL RUN" : "READY"}</strong></div>
        {cuesEnabled ? <p className="presenter-cue">{presenter.active ? presenterPhases[presenter.phase].cue : "Deterministic replay · acquisition → outage → recovery → Critical evidence hold"}</p> : null}
        {!operatorAuthorized ? <form className="operator-form" onSubmit={(event) => void unlockControls(event)}>
          <label htmlFor="operator-token">OPERATOR ACCESS</label>
          <input id="operator-token" type="password" autoComplete="off" placeholder="Enter control token" value={operatorToken} onChange={(event) => setOperatorToken(event.target.value)} required aria-describedby={operatorError ? "operator-error" : undefined} />
          <button type="submit" disabled={operatorBusy}>Unlock</button>
          {operatorError ? <span id="operator-error" role="alert">{operatorError}</span> : null}
        </form> : <button type="button" className="operator-lock" onClick={() => void lockControls()}>Operator unlocked · Lock</button>}
        <button type="button" className="cue-toggle" aria-pressed={cuesEnabled} onClick={() => setCuesEnabled(!cuesEnabled)}>CUES {cuesEnabled ? "ON" : "OFF"}</button>
      </section>
      {connectionState !== "live" ? <div className={`connection-banner state-${connectionState}`} role="status" aria-live="polite">
        <strong>{connectionState === "loading" ? "LOADING GROUND SNAPSHOT" : connectionState === "disconnected" ? "API DISCONNECTED · LAST VALID SNAPSHOT HELD" : "API ERROR · RETRYING"}</strong>
        <span>{errorMessage ?? "Connecting to the mission API."}</span>
        <button type="button" onClick={() => setRetryToken((token) => token + 1)}>Retry now</button>
      </div> : null}

      <div className="main-grid">
        <aside className="object-rail" aria-label="Scenario objects">
          <div className="rail-heading"><h2>OBJECTS</h2><span>{objects.length.toString().padStart(2, "0")}</span></div>
          <div className="object-list">
            {orderedObjects.map((object, index) => (
              <button
                key={object.object_id}
                type="button"
                className={`object-row kind-${object.kind} ${object.kind !== "debris" ? "pinned" : ""} ${selectedId === object.object_id ? "selected" : ""}`}
                aria-label={`Select ${object.name}, ${object.kind}`}
                aria-pressed={selectedId === object.object_id}
                onClick={() => setSelectedId(object.object_id)}
              >
                <span className="object-marker" />
                <span className="object-index">{(index + 1).toString().padStart(2, "0")}</span>
                <span className="object-copy"><strong>{object.object_id}</strong><small>{object.name}</small></span>
                <span className="object-kind">{object.kind === "protected" ? "PROTECTED" : object.kind === "hazardous" ? "HAZARD" : "DEBRIS"}</span>
              </button>
            ))}
          </div>
          <div className="rail-legend" aria-label="Object styles">
            <span><i className="legend-dot protected" />PROTECTED</span>
            <span><i className="legend-dot debris" />DEBRIS</span>
            <span><i className="legend-dot hazardous" />HAZARDOUS</span>
          </div>
        </aside>

        <div className="center-stack">
          <section className={`viewport ${stale || !connected ? "is-stale" : ""}`} data-stale={stale || !connected} data-marker-source="tracks" aria-label="Earth and estimated ground tracks">
            <GlobeScene objects={objects} tracks={tracks} selectedId={selectedId} evaluationOverlay={selectedEvaluationOverlay} focusEvent={activeConjunctions.some((event) => event.event_id === activeEventId) ? selectedConjunctionDetail ?? undefined : undefined} />
            <span className="latitude-label north">90° N</span>
            <span className="latitude-label south">90° S</span>
            <span className="viewport-caption">OBJECTS: GROUND TRACK ESTIMATES</span>
            {selectedConjunctionDetail && activeConjunctions.some((event) => event.event_id === activeEventId) ? (
              <div className="pair-focus-label">
                PAIR FOCUS · {selectedConjunctionDetail.summary.protected_id} ↔ {selectedConjunctionDetail.summary.debris_id}
                <strong>TCA +{selectedConjunctionDetail.summary.seconds_to_tca.toFixed(1)} SIM S · MISS {selectedConjunctionDetail.summary.miss_distance_km.toFixed(1)} KM</strong>
              </div>
            ) : null}
            {stale || !connected ? <div className="stale-banner">{!connected ? "GROUND LINK UNAVAILABLE" : "GROUND DATA STALE"} <strong>{Math.floor(link?.data_age_sim_s ?? 0)} SIM S OLD</strong></div> : null}
            {link?.state === "RECOVERING" ? <div className="recovery-banner">RECOVERING · {link.queue_depth} BUFFERED OBSERVATIONS</div> : null}
            <div className="reticle left" aria-hidden="true" />
            <div className="reticle right" aria-hidden="true" />
          </section>

          <details className={`communication-panel link-${link?.state.toLowerCase() ?? "connecting"}`} aria-label="Communication link">
            <summary><span>COMMUNICATION STATE</span><strong><i className="communication-status-dot" />GROUND LINK: {linkState}</strong><span className="communication-expand">DETAILS</span></summary>
            <div className="comm-detail-body">
            <div className="comm-topline">
              <div className="comm-state"><span>COMMUNICATION LINK</span><strong aria-live="polite">{linkState}</strong></div>
              <div className="comm-controls" aria-label="Link controls">
                <button type="button" aria-pressed={linkState === "UP"} disabled={!operatorAuthorized || !snapshot || busy !== null || presenter.active} onClick={() => void runLinkControl("normal")}>Normal</button>
                <button type="button" aria-pressed={linkState === "DEGRADED"} disabled={!operatorAuthorized || !snapshot || busy !== null || presenter.active} onClick={() => void runLinkControl("degraded")}>Degraded</button>
                <button type="button" aria-pressed={linkState === "DOWN"} disabled={!operatorAuthorized || !snapshot || busy !== null || presenter.active} onClick={() => void runLinkControl("outage")}>Outage</button>
                <button type="button" aria-pressed={linkState === "RECOVERING"} disabled={!operatorAuthorized || !snapshot || busy !== null || presenter.active} onClick={() => void runLinkControl("recovery")}>Recovery</button>
              </div>
            </div>
            <div className="comm-metrics">
              <div><span>QUEUE DEPTH</span><strong data-metric="queue-depth">{link?.queue_depth ?? "—"}</strong></div>
              <div><span>DATA AGE</span><strong data-metric="data-age">{link?.data_age_sim_s == null ? "—" : `${Math.floor(link.data_age_sim_s)} s`}</strong></div>
              <div><span>LATENCY</span><strong>{link?.last_latency_ms == null ? "—" : `${Math.round(link.last_latency_ms)} ms`}</strong></div>
              <div><span>DELIVERED</span><strong data-metric="delivered">{link?.delivered ?? "—"}</strong></div>
              <div><span>DROPPED</span><strong>{link?.dropped ?? "—"}</strong></div>
              <div><span>DUPLICATES</span><strong>{link?.duplicates ?? "—"}</strong></div>
            </div>
            <div className="comm-bottomline">
              <div className="comm-contact"><span>LAST CONTACT</span><strong>{formatUtc(link?.last_contact_utc ?? undefined)}</strong></div>
              <div className="comm-events"><span>RECENT EVENTS</span><div>{recentEvents.length ? recentEvents.map((event) => <p key={event.event_id}><b>{event.kind}</b> {event.message}</p>) : <p>NO LINK EVENTS</p>}</div></div>
            </div>
            </div>
          </details>
        </div>

        <aside className="command-sidebar" aria-label="Conjunction and telemetry command panel">
          <EncounterOverview detail={selectedConjunctionDetail} connected={connected && !stale} />
          <details className="alerts-details" open={!selectedConjunctionDetail || selectedConjunctionDetail.summary.state === "CLEARED" || selectedConjunctionDetail.summary.state === "PASSED"}>
            <summary><span>RISK ALERTS</span><strong>{activeConjunctions.length.toString().padStart(2, "0")}</strong></summary>
          <AlertRail
            events={displayedConjunctions}
            selectedEventId={activeEventId}
            config={conjunctionConfig}
            onSelect={selectConjunction}
          />
          </details>
          <details className="track-details">
            <summary><span>TRACK DETAILS &amp; EVIDENCE</span><strong>{selectedObject?.object_id ?? "—"}</strong></summary>
          <div className={`telemetry-panel ${stale ? "is-stale" : ""} ${selectedConjunctionDetail ? "has-risk" : ""}`} aria-label="Selected object telemetry">
          {selectedConjunctionDetail ? (
            <RiskEvidencePanel
              detail={selectedConjunctionDetail}
              evaluation={selectedConjunctionEvaluation}
              busy={!operatorAuthorized || busy !== null}
              onAcknowledge={() => void acknowledgeSelected()}
            />
          ) : null}
          <section className="panel-section object-section">
            <h2>SELECTED OBJECT</h2>
            <p className={`object-name kind-text-${selectedObject?.kind ?? "protected"}`}>{selectedObject?.object_id ?? "—"}</p>
            <p className="selected-description">{selectedObject?.name ?? "AWAITING SCENARIO"} <span>·</span> {selectedObject?.kind.toUpperCase() ?? "—"}</p>
            {selectedSize?.evidence_count ? <div className="object-size"><strong>ESTIMATED DIAMETER {selectedSize.diameter_min_m.toFixed(2)}–{selectedSize.diameter_max_m.toFixed(2)} M</strong><span>{selectedSize.evidence_count} brightness samples · reflectivity {selectedSize.reflectivity_min.toFixed(1)}–{selectedSize.reflectivity_max.toFixed(1)} · {selectedSize.stale ? "STALE" : "CURRENT"}</span></div> : null}
          </section>

          <section className="panel-section observation-section">
            <h2>TRACK ESTIMATE</h2>
            {stale ? <p className="telemetry-stale">GROUND DATA AGING · FILTER PREDICTING</p> : null}
            <p className="section-label">POSITION <span>·</span> KM</p>
            <VectorTable values={selectedTrack?.estimated_state.position_km} />
            <p className="section-label velocity-label">VELOCITY <span>·</span> KM/S</p>
            <VectorTable values={selectedTrack?.estimated_state.velocity_km_s} velocity />
            <p className="noise-note">MEASUREMENT NOISE σ {selectedObservation?.position_sigma_km.toFixed(1) ?? "—"} KM / {selectedObservation?.velocity_sigma_km_s.toFixed(3) ?? "—"} KM/S</p>
          </section>

          <section className="panel-section track-section">
            <h2>TRACK QUALITY</h2>
            <div className={`track-status status-${selectedTrack?.status.toLowerCase() ?? "unknown"}`} data-track-status>{selectedTrack?.status ?? "AWAITING GROUND DATA"}</div>
            <div className="detail-row"><span>POSITION σ</span><strong>{selectedTrack ? `${selectedTrack.position_sigma_km.toFixed(2)} km` : "—"}</strong></div>
            <div className="detail-row"><span>VELOCITY σ</span><strong>{selectedTrack ? `${selectedTrack.velocity_sigma_km_s.toFixed(4)} km/s` : "—"}</strong></div>
            <div className="detail-row"><span>DATA AGE</span><strong>{selectedTrack ? `${Math.floor(selectedTrack.data_age_sim_s)} sim s` : "—"}</strong></div>
            <div className="detail-row"><span>ACCEPTED / REJECTED</span><strong>{selectedTrack ? `${selectedTrack.accepted_count} / ${selectedTrack.rejected_count}` : "—"}</strong></div>
            <div className="detail-row"><span>POSITION RESIDUAL</span><strong>{selectedTrack?.residual_position_km == null ? "—" : `${selectedTrack.residual_position_km.toFixed(2)} km`}</strong></div>
            <div className="detail-row"><span>VELOCITY RESIDUAL</span><strong>{selectedTrack?.residual_velocity_km_s == null ? "—" : `${selectedTrack.residual_velocity_km_s.toFixed(4)} km/s`}</strong></div>
            <div className="detail-row"><span>LAST NIS</span><strong>{selectedTrack?.last_nis == null ? "—" : selectedTrack.last_nis.toFixed(2)}</strong></div>
            <p className="uncertainty-note">2σ SPATIAL ENVELOPE · SCHEMATIC ×8 WITH LIMITS</p>
          </section>

          <section className="panel-section evaluation-section">
            <h2>EVALUATION ONLY</h2>
            <button type="button" className="evaluation-toggle" disabled={process.env.NEXT_PUBLIC_EVALUATION_MODE === "false"} aria-pressed={evaluationEnabled} onClick={() => {
              setEvaluationEnabled((enabled) => !enabled);
              setEvaluation(null);
              setMissionEvidence(null);
            }}>{process.env.NEXT_PUBLIC_EVALUATION_MODE === "false" ? "Evaluation disabled" : evaluationEnabled ? "Hide overlays" : "Show measurement + truth"}</button>
            {evaluationEnabled ? (
              <div className="evaluation-metrics">
                <div className="detail-row"><span>RAW RMSE</span><strong>{evaluation?.metrics.raw_position_rmse_km == null ? "—" : `${evaluation.metrics.raw_position_rmse_km.toFixed(2)} km`}</strong></div>
                <div className="detail-row"><span>FILTERED RMSE</span><strong>{evaluation?.metrics.filtered_position_rmse_km == null ? "—" : `${evaluation.metrics.filtered_position_rmse_km.toFixed(2)} km`}</strong></div>
                <p><i className="overlay-dot raw" /> RAW LAST MEASUREMENT <i className="overlay-dot truth" /> SIMULATOR TRUTH</p>
              </div>
            ) : null}
          </section>

          <section className="panel-section link-section">
            <h2>API STATUS</h2>
            <p className={`link-state ${connected ? "connected" : "offline"}`} aria-live="polite"><span className="status-dot" />{connected ? link?.state === "RECOVERING" ? "RESYNCHRONIZING" : "CONNECTED" : connectionState === "loading" ? "CONNECTING" : "DISCONNECTED"}</p>
          </section>
          </div>
          </details>
        </aside>
      </div>

      <MissionTimeline
        elapsed={snapshot?.clock.elapsed_sim_seconds ?? 0}
        linkState={link?.state}
        queueDepth={link?.queue_depth ?? 0}
        evidence={missionEvidence}
        history={conjunctionHistory}
        epochUtc={snapshot?.scenario.epoch_utc}
        conjunction={activeConjunctions.find((event) => event.event_id === activeEventId) ?? activeConjunctions[0]}
      />

      <MissionEvidencePanel
        evidence={missionEvidence}
        selectedId={selectedId}
        eventId={activeEventId}
        evaluationEnabled={evaluationEnabled}
        onReport={() => { if (activeEventId) window.open(exportUrl(`/api/incidents/${encodeURIComponent(activeEventId)}/report`, evaluationEnabled), "_blank", "noopener,noreferrer"); }}
        onJson={() => { if (activeEventId) void downloadExport(`/api/incidents/${encodeURIComponent(activeEventId)}/evidence.json`, "orbital-sentinel-evidence.json"); }}
        onCsv={() => void downloadExport("/api/mission/metrics.csv", "orbital-sentinel-metrics.csv")}
      />

      <footer className="bottom-bar">
        <div><strong>{objects.length.toString().padStart(2, "0")} TRACKED OBJECTS</strong><span className="footer-divider" />SAMPLE PERIOD: 30 SIM S</div>
        <div>LAST GROUND SAMPLE: <strong className="footer-time">{formatUtc(selectedTrack?.last_observed_at_utc)}</strong></div>
      </footer>
    </main>
  );
}
