"use client";

import dynamic from "next/dynamic";
import { useEffect, useRef, useState } from "react";
import { AlertRail, RiskEvidencePanel } from "./conjunction-alerts";
import { MissionEvidencePanel } from "./mission-evidence";
import {
  acknowledgeConjunction,
  controlLink,
  controlScenario,
  getConjunctionConfig,
  getConjunctionDetail,
  getEvaluation,
  getLinkEvents,
  getMissionEvidence,
  getScenario,
  exportUrl,
  type CommunicationEvent,
  type ConjunctionConfig,
  type ConjunctionDetail,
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
  const [busy, setBusy] = useState<string | null>(null);
  const [events, setEvents] = useState<CommunicationEvent[]>([]);
  const [evaluationEnabled, setEvaluationEnabled] = useState(false);
  const [evaluation, setEvaluation] = useState<EvaluationSnapshot | null>(null);
  const [missionEvidence, setMissionEvidence] = useState<MissionEvidence | null>(null);
  const [conjunctionConfig, setConjunctionConfig] = useState<ConjunctionConfig | null>(null);
  const [conjunctionDetail, setConjunctionDetail] = useState<ConjunctionDetail | null>(null);
  const [selectedEventId, setSelectedEventId] = useState<string | null>(null);
  const pollingController = useRef<AbortController | null>(null);
  const controlController = useRef<AbortController | null>(null);
  const requestGeneration = useRef(0);
  const mutating = useRef(false);

  useEffect(() => {
    let mounted = true;

    async function poll() {
      if (mutating.current || pollingController.current) return;
      const controller = new AbortController();
      const generation = requestGeneration.current;
      pollingController.current = controller;
      try {
        const next = await getScenario(controller.signal);
        if (mounted && generation === requestGeneration.current) {
          setSnapshot(next);
          setConnected(true);
        }
        const [nextEvents, nextEvaluation, nextConfig, nextMissionEvidence] = await Promise.allSettled([
          getLinkEvents(controller.signal),
          evaluationEnabled ? getEvaluation(controller.signal) : Promise.resolve(null),
          getConjunctionConfig(controller.signal),
          getMissionEvidence(evaluationEnabled, controller.signal),
        ]);
        if (mounted && generation === requestGeneration.current) {
          if (nextEvents.status === "fulfilled") setEvents(nextEvents.value);
          if (nextEvaluation.status === "fulfilled") setEvaluation(nextEvaluation.value);
          if (nextConfig.status === "fulfilled") setConjunctionConfig(nextConfig.value);
          if (nextMissionEvidence.status === "fulfilled") setMissionEvidence(nextMissionEvidence.value);
        }
      } catch {
        if (mounted && generation === requestGeneration.current) setConnected(false);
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
  }, [evaluationEnabled]);

  const activeConjunctions = snapshot?.active_conjunctions ?? [];
  const activeEventId = activeConjunctions.some((event) => event.event_id === selectedEventId)
    ? selectedEventId
    : activeConjunctions[0]?.event_id ?? null;

  useEffect(() => {
    if (!activeEventId) {
      setConjunctionDetail(null);
      return;
    }
    let mounted = true;
    const controller = new AbortController();
    async function pollDetail() {
      try {
        const detail = await getConjunctionDetail(activeEventId!, controller.signal);
        if (mounted) setConjunctionDetail(detail);
      } catch {
        if (mounted) setConjunctionDetail(null);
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
  ) {
    if (mutating.current) return;
    mutating.current = true;
    requestGeneration.current += 1;
    pollingController.current?.abort();
    const controller = new AbortController();
    controlController.current = controller;
    setBusy(label);
    try {
      const next = await execute(controller.signal);
      setSnapshot(next);
      setConnected(true);
      if (label === "reset") {
        setEvaluation(null);
        setMissionEvidence(null);
      }
      if (label === "reset") {
        setSelectedEventId(null);
        setConjunctionDetail(null);
      }
      try {
        setEvents(await getLinkEvents(controller.signal));
      } catch {
        // Control succeeded even if event history is temporarily unavailable.
      }
    } catch {
      if (!controller.signal.aborted) setConnected(false);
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
  const displayedConjunctions = activeConjunctions.map((event) =>
    event.event_id === selectedConjunctionDetail?.summary.event_id
      ? selectedConjunctionDetail.summary
      : event
  );
  const selectedConjunctionEvaluation = evaluationEnabled
    ? evaluation?.conjunctions.events.find((event) => event.event_id === activeEventId)
    : undefined;

  return (
    <main className="mission-shell min-h-screen">
      <header className="top-bar">
        <div className="brand">
          <svg className="brand-mark" viewBox="0 0 50 50" fill="none" aria-hidden="true">
            <ellipse cx="24" cy="25" rx="21" ry="9" transform="rotate(-35 24 25)" stroke="currentColor" strokeWidth="1.5" />
            <path d="M10 33C12 14 20 4 31 9c7 3 8 12 5 20" stroke="currentColor" strokeWidth="1.5" />
            <circle cx="42" cy="13" r="3" fill="currentColor" />
          </svg>
          <span className="brand-divider" />
          <span>ORBITAL SENTINEL</span>
        </div>
        <div className="header-status">
          <span className={`live-badge ${connected ? "is-connected" : ""}`}>
            <span className="status-dot" />{connected ? "LIVE" : "OFFLINE"}
          </span>
          <span className="header-clock">PS-02 / MISSION CONTROL</span>
        </div>
      </header>

      <section className="scenario-strip" aria-label="Scenario clock and controls">
        <div className="scenario-identity">
          <span className="strip-label">SCENARIO</span>
          <strong>SILENT SHARD</strong>
          <span className={`run-state ${running ? "running" : "paused"}`}>
            {running ? "RUNNING" : "PAUSED"}
          </span>
        </div>
        <div className="scenario-readouts">
          <div><span className="strip-label">SCENARIO TIME</span><strong className="scenario-time">{formatUtc(snapshot?.clock.scenario_time_utc)}</strong></div>
          <div><span className="strip-label">SPEED</span><strong>{snapshot ? `${snapshot.clock.speed}×` : "—"}</strong></div>
        </div>
        <div className="scenario-controls">
          <button type="button" onClick={() => void runControl("start")} disabled={!snapshot || running || busy !== null}>Start</button>
          <button type="button" onClick={() => void runControl("pause")} disabled={!snapshot || !running || busy !== null}>Pause</button>
          <button type="button" onClick={() => void runControl("reset")} disabled={!snapshot || busy !== null}>Reset</button>
        </div>
      </section>

      <div className="main-grid">
        <aside className="object-rail" aria-label="Scenario objects">
          <div className="rail-heading"><h2>OBJECTS</h2><span>{objects.length.toString().padStart(2, "0")}</span></div>
          <div className="object-list">
            {objects.map((object) => (
              <button
                key={object.object_id}
                type="button"
                className={`object-row kind-${object.kind} ${selectedId === object.object_id ? "selected" : ""}`}
                aria-label={`Select ${object.name}, ${object.kind}`}
                aria-pressed={selectedId === object.object_id}
                onClick={() => setSelectedId(object.object_id)}
              >
                <span className="object-marker" />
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

        <AlertRail
          events={displayedConjunctions}
          selectedEventId={activeEventId}
          config={conjunctionConfig}
          onSelect={selectConjunction}
        />

        <div className="center-stack">
          <section className={`viewport ${stale ? "is-stale" : ""}`} data-stale={stale} data-marker-source="tracks" aria-label="3D Earth and estimated ground tracks">
            <GlobeScene objects={objects} tracks={tracks} selectedId={selectedId} evaluationOverlay={selectedEvaluationOverlay} focusEvent={selectedConjunctionDetail ?? undefined} />
            <span className="latitude-label north">90° N</span>
            <span className="latitude-label south">90° S</span>
            <span className="viewport-caption">EARTH-CENTERED VIEW <span>·</span> KALMAN TRACK ESTIMATES</span>
            {selectedConjunctionDetail ? (
              <div className="pair-focus-label">
                PAIR FOCUS · {selectedConjunctionDetail.summary.protected_id} ↔ {selectedConjunctionDetail.summary.debris_id}
                <strong>TCA +{selectedConjunctionDetail.summary.seconds_to_tca.toFixed(1)} SIM S · MISS {selectedConjunctionDetail.summary.miss_distance_km.toFixed(1)} KM</strong>
              </div>
            ) : null}
            {stale ? <div className="stale-banner">GROUND DATA STALE <strong>{Math.floor(link?.data_age_sim_s ?? 0)} SIM S OLD</strong></div> : null}
            <div className="reticle left" aria-hidden="true" />
            <div className="reticle right" aria-hidden="true" />
          </section>

          <section className={`communication-panel link-${link?.state.toLowerCase() ?? "connecting"}`} aria-label="Communication link">
            <div className="comm-topline">
              <div className="comm-state"><span>COMMUNICATION LINK</span><strong aria-live="polite">{linkState}</strong></div>
              <div className="comm-controls" aria-label="Link controls">
                <button type="button" aria-pressed={linkState === "UP"} disabled={!snapshot || busy !== null} onClick={() => void runLinkControl("normal")}>Normal</button>
                <button type="button" aria-pressed={linkState === "DEGRADED"} disabled={!snapshot || busy !== null} onClick={() => void runLinkControl("degraded")}>Degraded</button>
                <button type="button" aria-pressed={linkState === "DOWN"} disabled={!snapshot || busy !== null} onClick={() => void runLinkControl("outage")}>Outage</button>
                <button type="button" aria-pressed={linkState === "RECOVERING"} disabled={!snapshot || busy !== null} onClick={() => void runLinkControl("recovery")}>Recovery</button>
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
          </section>
        </div>

        <aside className={`telemetry-panel ${stale ? "is-stale" : ""} ${selectedConjunctionDetail ? "has-risk" : ""}`} aria-label="Selected object telemetry">
          {selectedConjunctionDetail ? (
            <RiskEvidencePanel
              detail={selectedConjunctionDetail}
              evaluation={selectedConjunctionEvaluation}
              busy={busy !== null}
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
            <button type="button" className="evaluation-toggle" aria-pressed={evaluationEnabled} onClick={() => {
              setEvaluationEnabled((enabled) => !enabled);
              setEvaluation(null);
              setMissionEvidence(null);
            }}>{evaluationEnabled ? "Hide overlays" : "Show measurement + truth"}</button>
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
            <p className={`link-state ${connected ? "connected" : "offline"}`} aria-live="polite"><span className="status-dot" />{connected ? "CONNECTED" : "AWAITING API"}</p>
          </section>
        </aside>
      </div>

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
