"use client";

import type {
  ConjunctionConfig,
  ConjunctionDetail,
  ConjunctionEvaluation,
  ConjunctionSummary,
} from "@/lib/scenario";

const priority = { CRITICAL: 3, HIGH: 2, MEDIUM: 1, LOW: 0 };

function utc(value: string): string {
  return new Date(value).toISOString().slice(0, 19).replace("T", " ") + " UTC";
}

export function AlertRail({
  events,
  selectedEventId,
  config,
  onSelect,
}: {
  events: ConjunctionSummary[];
  selectedEventId: string | null;
  config: ConjunctionConfig | null;
  onSelect: (event: ConjunctionSummary) => void;
}) {
  const active = events.filter((event) => event.state !== "CLEARED" && event.state !== "PASSED").sort(
    (a, b) => priority[b.band] - priority[a.band] ||
      new Date(a.tca_utc).getTime() - new Date(b.tca_utc).getTime() ||
      a.event_id.localeCompare(b.event_id),
  );
  const archived = events.filter((event) => event.state === "CLEARED" || event.state === "PASSED")
    .sort((a, b) => new Date(b.tca_utc).getTime() - new Date(a.tca_utc).getTime());
  function card(event: ConjunctionSummary) {
    const past = event.state === "CLEARED" || event.state === "PASSED";
    return (
      <button key={event.event_id} type="button"
        className={`alert-card band-${event.band.toLowerCase()} ${past ? "archived" : ""} ${selectedEventId === event.event_id ? "selected" : ""}`}
        aria-pressed={selectedEventId === event.event_id} onClick={() => onSelect(event)} data-event-id={event.event_id}>
        <span className="alert-card-top"><strong>{past ? "PAST ENCOUNTER" : event.band}</strong><small>{event.band} · {event.state}</small></span>
        <span className="alert-pair">{event.protected_id} <i>↔</i> {event.debris_id}</span>
        <span className="alert-card-bottom">
          <span>MISS {event.miss_distance_km.toFixed(1)} KM</span>
          <span>{past ? `LAST TCA ${utc(event.tca_utc)}` : `TCA +${Math.round(event.seconds_to_tca)} S`}</span>
        </span>
        {event.stale ? <span className="alert-stale">STALE TRACK INPUT · σ {event.combined_position_sigma_km.toFixed(1)} KM</span> : null}
      </button>
    );
  }
  return (
    <aside className={`alert-rail ${archived.length ? "has-archive" : ""}`} aria-label="Conjunction alerts">
      <div className="alert-heading"><h2>RISK ALERTS</h2><span>{active.length.toString().padStart(2, "0")}</span></div>
      <p className="alert-subhead">DEMO SCREENING · NOT COLLISION PROBABILITY</p>
      <div className="alert-list">
        {active.length ? active.map(card) : (
          <div className="alert-empty">
            <strong>NO ACTIVE WARNINGS</strong>
            <span>{archived.length ? "The encounter has passed the current screen. Its recorded assessment is below." : "Prediction starts when both tracks have 3 accepted samples."}</span>
          </div>
        )}
      </div>
      {archived.length ? <section className="alert-archive" aria-label="Past encounters">
        <div className="alert-heading"><h3>PAST ENCOUNTERS</h3><span>{archived.length.toString().padStart(2, "0")}</span></div>
        <p className="alert-subhead">RECORDED ASSESSMENTS · NOT CURRENT WARNINGS</p>
        <div className="alert-list">{archived.map(card)}</div>
      </section> : null}
      <div className="alert-thresholds">
        <strong>DEMO THRESHOLDS</strong>
        {config ? (
          <>
            <span>BROAD SCREEN ≤ {config.screen_distance_km.toFixed(0)} KM · HORIZON {config.horizon_sim_s.toFixed(0)} S</span>
            <span>WARNING ≤ {config.medium_guarded_miss_km.toFixed(0)} KM · HIGH ≤ {config.high_guarded_miss_km.toFixed(0)} KM / {config.high_lead_sim_s.toFixed(0)} S</span>
            <span>CRITICAL ≤ {config.critical_guarded_miss_km.toFixed(0)} KM / {config.critical_lead_sim_s.toFixed(0)} S</span>
            <span>GUARD min({config.uncertainty_sigma_multiplier}σ, {config.max_uncertainty_allowance_km.toFixed(0)} KM)</span>
          </>
        ) : <span>AWAITING CONFIGURATION</span>}
      </div>
    </aside>
  );
}

function RelativeDistanceChart({ detail }: { detail: ConjunctionDetail }) {
  const points = detail.evidence.distance_curve;
  const past = detail.summary.state === "CLEARED" || detail.summary.state === "PASSED";
  if (points.length < 2) return null;
  const min = Math.min(...points.map((point) => point.distance_km));
  const max = Math.max(...points.map((point) => point.distance_km));
  const span = Math.max(1, max - min);
  const horizon = detail.config.horizon_sim_s;
  const path = points.map((point, index) => {
    const x = 10 + 280 * point.offset_sim_s / horizon;
    const y = 79 - 61 * (point.distance_km - min) / span;
    return `${index ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(" ");
  const tcaX = 10 + 280 * detail.summary.seconds_to_tca / horizon;
  const tcaY = 79 - 61 * (detail.summary.miss_distance_km - min) / span;
  return (
    <div className="distance-chart" aria-label="Predicted relative distance through the screening horizon">
      <div className="distance-chart-head"><span>RELATIVE DISTANCE</span><strong>{min.toFixed(0)}–{max.toFixed(0)} KM</strong></div>
      <svg viewBox="0 0 300 100" role="img" aria-label="Constant-velocity relative distance curve and TCA marker">
        <line x1="10" y1="79" x2="290" y2="79" stroke="#38576d" />
        <path d={path} fill="none" stroke="#36dce8" strokeWidth="2" />
        <line x1={tcaX} y1="12" x2={tcaX} y2="79" stroke="#ffb65d" strokeDasharray="3 3" />
        <circle cx={tcaX} cy={Math.max(10, Math.min(79, tcaY))} r="4" fill="#ffb65d" />
      </svg>
      <div className="distance-chart-axis"><span>{past ? "LAST ASSESSMENT" : "NOW"}</span><span>TCA +{detail.summary.seconds_to_tca.toFixed(1)} S</span><span>+{horizon.toFixed(0)} S</span></div>
      <p className="chart-summary">{past ? "At the last screened assessment, the predicted closest approach was" : `Predicted closest approach in ${detail.summary.seconds_to_tca.toFixed(1)} simulated seconds at`} {detail.summary.miss_distance_km.toFixed(2)} km. Chart range {min.toFixed(1)} to {max.toFixed(1)} km.</p>
    </div>
  );
}

function RelativeEncounterChart({ detail }: { detail: ConjunctionDetail }) {
  const [rx, ry] = detail.evidence.relative_position_km;
  const [vx, vy] = detail.evidence.relative_velocity_km_s;
  const magnitude = Math.max(1, Math.hypot(rx, ry));
  const velocityMagnitude = Math.max(0.0001, Math.hypot(vx, vy));
  const shardX = 80 + 47 * rx / magnitude;
  const shardY = 48 - 27 * ry / magnitude;
  const vectorX = 23 * vx / velocityMagnitude;
  const vectorY = -16 * vy / velocityMagnitude;
  return (
    <div className="encounter-chart" aria-label="Relative encounter geometry in the SAT-01 frame">
      <div className="distance-chart-head"><span>RELATIVE ENCOUNTER</span><strong>SAT-01 FRAME</strong></div>
      <svg viewBox="0 0 160 92" role="img" aria-label="SAT-01 at the origin and SHARD-09 relative trajectory toward closest approach">
        <defs>
          <marker id="encounter-arrow" viewBox="0 0 6 6" refX="5" refY="3" markerWidth="5" markerHeight="5" orient="auto"><path d="M0 0L6 3L0 6Z" fill="#ff3f72" /></marker>
        </defs>
        <path d="M10 48H150M80 10V84" className="encounter-grid-axis" />
        <circle cx="80" cy="48" r="24" className="encounter-corridor" />
        <circle cx="80" cy="48" r="4.5" className="encounter-satellite" />
        <text x="86" y="43">SAT-01</text>
        <circle cx={shardX} cy={shardY} r="4.5" className="encounter-shard" />
        <path d={`M${shardX.toFixed(1)} ${shardY.toFixed(1)}L${(shardX + vectorX).toFixed(1)} ${(shardY + vectorY).toFixed(1)}`} className="encounter-vector" markerEnd="url(#encounter-arrow)" />
        <text x={Math.min(118, shardX + 6)} y={Math.max(13, shardY - 7)}>SHARD-09</text>
        <circle cx="80" cy="48" r="2" className="encounter-tca" />
      </svg>
      <div className="encounter-legend"><span><i className="cyan" />PROTECTED</span><span><i className="magenta" />RELATIVE TRAJECTORY</span><span><i className="dashed" />UNCERTAINTY</span></div>
    </div>
  );
}

export function RiskEvidencePanel({
  detail,
  evaluation,
  busy,
  onAcknowledge,
}: {
  detail: ConjunctionDetail;
  evaluation?: ConjunctionEvaluation;
  busy: boolean;
  onAcknowledge: () => void;
}) {
  const { summary, evidence, config } = detail;
  const past = summary.state === "CLEARED" || summary.state === "PASSED";
  const canAcknowledge = summary.state !== "ACKNOWLEDGED" &&
    summary.state !== "CLEARED" && summary.state !== "PASSED";
  return (
    <section className={`risk-evidence band-${summary.band.toLowerCase()}`} aria-label="Selected conjunction risk evidence">
      <div className="risk-heading"><span>CONJUNCTION EVIDENCE</span><small>{summary.state}</small></div>
      <div className="risk-band"><strong>{summary.band}</strong></div>
      <div className="risk-pair">{summary.protected_id} <span>↔</span> {summary.debris_id}</div>
      <div className="risk-state-line"><span>REVISION {summary.revision_count.toString().padStart(2, "0")}</span><span>{summary.stale ? "STALE INPUT" : "CURRENT TRACK INPUT"}</span></div>
      <p className="risk-disclaimer">DEMONSTRATION RISK BAND · NO OPERATIONAL COLLISION PROBABILITY</p>
      {past ? <p className="risk-archive-note">Past encounter · figures below are from the last screened assessment, not a current warning.</p> : null}
      <div className="risk-numbers">
        <div><span>{past ? "LAST PREDICTED TCA" : "TCA COUNTDOWN"}</span><strong>{past ? utc(summary.tca_utc) : `+${summary.seconds_to_tca.toFixed(0)} SIM S`}</strong></div>
        <div><span>NOMINAL MISS</span><strong>{summary.miss_distance_km.toFixed(2)} KM</strong></div>
        <div><span>GUARDED MISS</span><strong>{summary.guarded_miss_distance_km.toFixed(2)} KM</strong></div>
        <div><span>COMBINED POSITION σ</span><strong>{summary.combined_position_sigma_km.toFixed(2)} KM</strong></div>
      </div>
      <RelativeEncounterChart detail={detail} />
      <details className="risk-technical">
        <summary>TECHNICAL EVIDENCE</summary>
        <div className="risk-technical-grid">
          <div><span>TCA UTC</span><strong>{utc(summary.tca_utc)}</strong></div>
          <div><span>DETECTION LEAD</span><strong>{summary.first_detection_lead_time_sim_s.toFixed(1)} SIM S</strong></div>
          <div><span>RELATIVE SPEED</span><strong>{summary.relative_speed_km_s.toFixed(4)} KM/S</strong></div>
          <div><span>NORMALIZED MISS</span><strong>{summary.normalized_miss_distance.toFixed(1)} σ</strong></div>
        </div>
        {detail.size_estimate?.evidence_count ? (
          <div className="risk-size"><strong>DEBRIS SIZE · {detail.size_estimate.diameter_min_m.toFixed(2)}–{detail.size_estimate.diameter_max_m.toFixed(2)} M</strong><span>{detail.size_estimate.evidence_count} delivered optical samples · reflectivity {detail.size_estimate.reflectivity_min.toFixed(1)}–{detail.size_estimate.reflectivity_max.toFixed(1)}{detail.size_estimate.stale ? " · STALE" : ""}</span></div>
        ) : null}
        <RelativeDistanceChart detail={detail} />
        <div className="risk-reasons"><strong>WHY THIS BAND</strong>{evidence.reasons.map((reason) => <p key={reason}>{reason}</p>)}</div>
        <div className="risk-config">THRESHOLDS: BROAD ≤{config.screen_distance_km.toFixed(0)} KM · WARNING ≤{config.medium_guarded_miss_km.toFixed(0)} KM · HIGH ≤{config.high_guarded_miss_km.toFixed(0)} KM / {config.high_lead_sim_s.toFixed(0)} S · CRITICAL ≤{config.critical_guarded_miss_km.toFixed(0)} KM / {config.critical_lead_sim_s.toFixed(0)} S · GUARD ≤{config.max_uncertainty_allowance_km.toFixed(0)} KM</div>
        {evaluation ? <div className="risk-evaluation"><strong>EVALUATION ONLY</strong>{evaluation.truth_minimum_at_horizon_boundary ? <p>True minimum is at the horizon boundary; errors are censored.</p> : <><p>TRUE TCA {utc(evaluation.truth_minimum_at_utc)}</p><p>TCA ERROR {evaluation.tca_error_sim_s?.toFixed(1)} S · MISS ERROR {evaluation.miss_distance_error_km?.toFixed(2)} KM</p></>}<p>TRUTH MINIMUM {evaluation.truth_minimum_distance_km.toFixed(2)} KM</p></div> : null}
      </details>
      <button type="button" className="acknowledge-button" disabled={!canAcknowledge || busy} onClick={onAcknowledge}>
        {summary.state === "ACKNOWLEDGED" ? "ACKNOWLEDGED" : "ACKNOWLEDGE ALERT"}
      </button>
    </section>
  );
}
