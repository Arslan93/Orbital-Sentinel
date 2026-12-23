"use client";

import type { MissionEvidence } from "@/lib/scenario";

function metric(value: number | null | undefined, digits = 1): string {
  return value == null ? "—" : value.toFixed(digits);
}

export function MissionEvidencePanel({ evidence, selectedId, eventId, evaluationEnabled, onReport, onJson, onCsv }: {
  evidence: MissionEvidence | null;
  selectedId: string;
  eventId: string | null;
  evaluationEnabled: boolean;
  onReport: () => void;
  onJson: () => void;
  onCsv: () => void;
}) {
  const history = evidence?.uncertainty_history.filter((point) => point.object_id === selectedId) ?? [];
  const recent = history.slice(-20);
  const peak = Math.max(1, ...recent.map((point) => point.position_sigma_km));
  const curve = recent.map((point, index) => `${index ? "L" : "M"}${10 + index * 280 / Math.max(1, recent.length - 1)},${75 - point.position_sigma_km * 58 / peak}`).join(" ");
  const evaluation = evaluationEnabled ? evidence?.evaluation : undefined;
  const raw = evaluation?.metrics.raw_position_rmse_km;
  const filtered = evaluation?.metrics.filtered_position_rmse_km;
  const conjunction = evaluation?.conjunctions.events.find((item) => item.event_id === eventId);
  return (
    <details className="mission-evidence">
      <summary><span>MISSION EVIDENCE</span><strong>{eventId ? "INCIDENT READY" : "OPERATIONS"}</strong></summary>
      <div className="evidence-drawer-body" aria-label="Mission Evidence">
      <div className="mission-evidence-heading">
        <div><span>OPERATIONS / AUDIT TRAIL</span><h2>MISSION EVIDENCE</h2></div>
        <div className="evidence-actions">
          <button type="button" disabled={!eventId} onClick={onReport}>Print incident report</button>
          <button type="button" disabled={!eventId} onClick={onJson}>JSON evidence</button>
          <button type="button" onClick={onCsv}>CSV metrics</button>
        </div>
      </div>
      <div className="evidence-grid">
        <div className="evidence-block"><h3>TRACKING</h3><p>CONFIRMED <strong>{evidence?.tracking.confirmed ?? "—"}</strong></p><p>ACCEPTED / REJECTED <strong>{evidence ? `${evidence.tracking.accepted} / ${evidence.tracking.rejected}` : "—"}</strong></p><p>UNCERTAINTY HISTORY · {selectedId}</p><svg viewBox="0 0 300 85" role="img" aria-label="Selected object position uncertainty history"><path d={curve} fill="none" stroke="#38dce7" strokeWidth="2" /></svg><small>{recent.length} accepted samples · position σ in km; latest {recent.length ? metric(recent.at(-1)?.position_sigma_km, 2) : "—"} km, peak {recent.length ? metric(peak, 2) : "—"} km.</small></div>
        <div className="evidence-block"><h3>COMMUNICATION</h3><p>OBSERVATION-TO-GROUND AGE MEAN / P50 / P95 <strong>{metric(evidence?.communication.delay_mean_ms, 2)} / {metric(evidence?.communication.delay_p50_ms, 2)} / {metric(evidence?.communication.delay_p95_ms, 2)} MS</strong></p><p>TRANSPORT P50 / P95 <strong>{metric(evidence?.communication.transport_p50_ms, 2)} / {metric(evidence?.communication.transport_p95_ms, 2)} MS</strong></p><p>RECOVERY AGE P50 / P95 <strong>{metric(evidence?.communication.recovery_age_p50_ms, 2)} / {metric(evidence?.communication.recovery_age_p95_ms, 2)} MS</strong></p><p>LAST OUTAGE / RECOVERY <strong>{metric(evidence?.communication.last_outage_duration_s, 2)} / {metric(evidence?.communication.last_recovery_duration_s, 2)} S</strong></p><p>PEAK QUEUE <strong>{evidence?.communication.peak_queue_depth ?? "—"}</strong></p><p>DELIVERED / DROPPED <strong>{evidence ? `${evidence.communication.delivered} / ${evidence.communication.dropped}` : "—"}</strong></p><small>0 ms transport is the configured ideal link baseline; it does not represent real satellite latency.</small></div>
        <div className="evidence-block"><h3>SIZE & CONJUNCTION</h3><p>SIZE ESTIMATES <strong>{evidence?.sizes.estimates.filter((item) => item.evidence_count).length ?? "—"}</strong></p><p>ACTIVE / TOTAL ALERTS <strong>{evidence ? `${evidence.conjunctions.active_events} / ${evidence.conjunctions.total_events}` : "—"}</strong></p><p>RISK LABELS <strong>DEMONSTRATION ONLY</strong></p><p>SIZE ASSUMPTION <strong>REFLECTIVITY 0.2–0.8</strong></p></div>
        <div className="evidence-block evaluation-block"><h3>EVALUATION {evaluationEnabled ? "ON" : "OFF"}</h3>{evaluationEnabled ? <><p>RAW / FILTERED RMSE <strong>{metric(raw, 2)} / {metric(filtered, 2)} KM</strong></p><p>RMSE IMPROVEMENT <strong>{raw != null && filtered != null ? metric(raw - filtered, 2) : "—"} KM</strong></p><p>SIZE INTERVAL COVERAGE <strong>{evaluation?.sizes?.coverage_fraction == null ? "—" : `${(evaluation.sizes.coverage_fraction * 100).toFixed(0)}%`}</strong></p><p>TCA / MISS ERROR <strong>{metric(conjunction?.tca_error_sim_s)} S / {metric(conjunction?.miss_distance_error_km, 2)} KM</strong></p><p>TRUE DETECTION LEAD <strong>{metric(conjunction?.truth_detection_lead_time_sim_s)} S</strong></p></> : <p>Truth comparison is excluded from this view and exports until evaluation mode is enabled.</p>}</div>
      </div>
      <p className="evidence-disclaimer">Synthetic optical model · bounded reflectivity assumption · no operational collision probability or maneuver advice.</p>
      </div>
    </details>
  );
}
