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
  const ordered = [...events].sort(
    (a, b) => priority[b.band] - priority[a.band] ||
      new Date(a.tca_utc).getTime() - new Date(b.tca_utc).getTime() ||
      a.event_id.localeCompare(b.event_id),
  );
  return (
    <aside className="alert-rail" aria-label="Conjunction alerts">
      <div className="alert-heading"><h2>RISK ALERTS</h2><span>{ordered.length.toString().padStart(2, "0")}</span></div>
      <p className="alert-subhead">DEMO SCREENING · NOT COLLISION PROBABILITY</p>
      <div className="alert-list">
        {ordered.length ? ordered.map((event) => (
          <button
            key={event.event_id}
            type="button"
            className={`alert-card band-${event.band.toLowerCase()} ${selectedEventId === event.event_id ? "selected" : ""}`}
            aria-pressed={selectedEventId === event.event_id}
            onClick={() => onSelect(event)}
            data-event-id={event.event_id}
          >
            <span className="alert-card-top"><strong>{event.band}</strong><small>{event.state}</small></span>
            <span className="alert-pair">{event.protected_id} <i>↔</i> {event.debris_id}</span>
            <span className="alert-card-bottom">
              <span>MISS {event.miss_distance_km.toFixed(1)} KM</span>
              <span>TCA +{Math.round(event.seconds_to_tca)} S</span>
            </span>
            {event.stale ? <span className="alert-stale">STALE TRACK INPUT · σ {event.combined_position_sigma_km.toFixed(1)} KM</span> : null}
          </button>
        )) : (
          <div className="alert-empty">
            <strong>NO SCREENED PAIRS</strong>
            <span>Prediction starts when both tracks have 3 accepted samples.</span>
          </div>
        )}
      </div>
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
      <div className="distance-chart-axis"><span>NOW</span><span>TCA +{detail.summary.seconds_to_tca.toFixed(1)} S</span><span>+{horizon.toFixed(0)} S</span></div>
      <p className="chart-summary">Predicted closest approach in {detail.summary.seconds_to_tca.toFixed(1)} simulated seconds at {detail.summary.miss_distance_km.toFixed(2)} km. Chart range {min.toFixed(1)} to {max.toFixed(1)} km.</p>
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
  const canAcknowledge = summary.state !== "ACKNOWLEDGED" &&
    summary.state !== "CLEARED" && summary.state !== "PASSED";
  return (
    <section className={`risk-evidence band-${summary.band.toLowerCase()}`} aria-label="Selected conjunction risk evidence">
      <div className="risk-heading"><span>CONJUNCTION / EVIDENCE</span><strong>{summary.band}</strong></div>
      <div className="risk-pair">{summary.protected_id} <span>↔</span> {summary.debris_id}</div>
      <div className="risk-state-line"><span>{summary.state}</span><span>{summary.stale ? "STALE INPUT" : "CURRENT TRACK INPUT"}</span></div>
      <p className="risk-disclaimer">DEMONSTRATION RISK BAND · NO OPERATIONAL COLLISION PROBABILITY</p>
      <div className="risk-numbers">
        <div><span>TCA (UTC)</span><strong>{utc(summary.tca_utc)}</strong></div>
        <div><span>DETECTION LEAD</span><strong>{summary.first_detection_lead_time_sim_s.toFixed(1)} SIM S</strong></div>
        <div><span>MISS DISTANCE</span><strong>{summary.miss_distance_km.toFixed(2)} KM</strong></div>
        <div><span>RELATIVE SPEED</span><strong>{summary.relative_speed_km_s.toFixed(4)} KM/S</strong></div>
        <div><span>COMBINED POSITION σ</span><strong>{summary.combined_position_sigma_km.toFixed(2)} KM</strong></div>
        <div><span>GUARDED MISS</span><strong>{summary.guarded_miss_distance_km.toFixed(2)} KM</strong></div>
        <div><span>NORMALIZED MISS</span><strong>{summary.normalized_miss_distance.toFixed(1)} σ</strong></div>
        <div><span>MAX DATA AGE</span><strong>{summary.max_track_age_sim_s.toFixed(0)} SIM S</strong></div>
      </div>
      {detail.size_estimate?.evidence_count ? (
        <div className="risk-size">
          <strong>DEBRIS SIZE · {detail.size_estimate.diameter_min_m.toFixed(2)}–{detail.size_estimate.diameter_max_m.toFixed(2)} M</strong>
          <span>{detail.size_estimate.evidence_count} delivered optical samples · reflectivity {detail.size_estimate.reflectivity_min.toFixed(1)}–{detail.size_estimate.reflectivity_max.toFixed(1)} · signal ±{detail.size_estimate.signal_sigma_multiplier}σ · range ±{detail.size_estimate.range_sigma_multiplier}σ{detail.size_estimate.stale ? " · STALE" : ""}</span>
        </div>
      ) : null}
      <RelativeDistanceChart detail={detail} />
      <div className="risk-reasons">
        <strong>WHY THIS BAND</strong>
        {evidence.reasons.map((reason) => <p key={reason}>{reason}</p>)}
      </div>
      <div className="risk-config">
        THRESHOLDS: BROAD ≤{config.screen_distance_km.toFixed(0)} KM · WARNING ≤{config.medium_guarded_miss_km.toFixed(0)} KM · HIGH ≤{config.high_guarded_miss_km.toFixed(0)} KM / {config.high_lead_sim_s.toFixed(0)} S · CRITICAL ≤{config.critical_guarded_miss_km.toFixed(0)} KM / {config.critical_lead_sim_s.toFixed(0)} S · GUARD ≤{config.max_uncertainty_allowance_km.toFixed(0)} KM
      </div>
      {evaluation ? (
        <div className="risk-evaluation">
          <strong>EVALUATION ONLY</strong>
          {evaluation.truth_minimum_at_horizon_boundary ? (
            <p>True minimum is at the {config.horizon_sim_s.toFixed(0)} s horizon boundary; TCA and miss errors are censored.</p>
          ) : (
            <>
              <p>TRUE TCA {utc(evaluation.truth_minimum_at_utc)}</p>
              <p>TCA ERROR {evaluation.tca_error_sim_s?.toFixed(1)} S · MISS ERROR {evaluation.miss_distance_error_km?.toFixed(2)} KM</p>
              <p>TRUE DETECTION LEAD {evaluation.truth_detection_lead_time_sim_s?.toFixed(1)} S</p>
            </>
          )}
          <p>TRUTH MINIMUM IN HORIZON {evaluation.truth_minimum_distance_km.toFixed(2)} KM</p>
        </div>
      ) : null}
      <button type="button" className="acknowledge-button" disabled={!canAcknowledge || busy} onClick={onAcknowledge}>
        {summary.state === "ACKNOWLEDGED" ? "ACKNOWLEDGED" : "ACKNOWLEDGE ALERT"}
      </button>
    </section>
  );
}
