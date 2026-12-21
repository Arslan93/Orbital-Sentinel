"""Privacy-preserving incident report and machine-readable metrics export."""

from csv import writer
from html import escape
from io import StringIO

from .models import IncidentEvidence, MissionEvidence


def metrics_csv(evidence: MissionEvidence) -> str:
    output = StringIO()
    csv = writer(output)
    csv.writerow(("metric", "value", "unit"))
    comm = evidence.communication
    tracking = evidence.tracking
    conjunctions = evidence.conjunctions
    rows = (
        ("scenario_time_utc", evidence.scenario_time_utc.isoformat(), "UTC"),
        ("tracking_accepted", tracking.accepted, "observations"),
        ("tracking_rejected", tracking.rejected, "observations"),
        ("communication_delay_mean", comm.delay_mean_ms, "ms"),
        ("communication_delay_p50", comm.delay_p50_ms, "ms"),
        ("communication_delay_p95", comm.delay_p95_ms, "ms"),
        ("communication_transport_p50", comm.transport_p50_ms, "ms"),
        ("communication_transport_p95", comm.transport_p95_ms, "ms"),
        ("communication_recovery_age_p50", comm.recovery_age_p50_ms, "ms"),
        ("communication_recovery_age_p95", comm.recovery_age_p95_ms, "ms"),
        ("communication_outage_duration", comm.last_outage_duration_s, "s"),
        ("communication_peak_queue", comm.peak_queue_depth, "observations"),
        ("communication_recovery_duration", comm.last_recovery_duration_s, "s"),
        ("communication_delivered", comm.delivered, "observations"),
        ("communication_dropped", comm.dropped, "observations"),
        ("communication_duplicates", comm.duplicates, "observations"),
        ("conjunction_active", conjunctions.active_events, "events"),
        ("conjunction_total", conjunctions.total_events, "events"),
    )
    csv.writerows((name, "" if value is None else value, unit) for name, value, unit in rows)
    for estimate in evidence.sizes.estimates:
        csv.writerow((f"size_{estimate.object_id}_min", estimate.diameter_min_m, "m"))
        csv.writerow((f"size_{estimate.object_id}_max", estimate.diameter_max_m, "m"))
        csv.writerow((f"size_{estimate.object_id}_observations", estimate.evidence_count, "observations"))
    if evidence.evaluation is not None:
        values = evidence.evaluation.metrics
        raw, filtered = values.raw_position_rmse_km, values.filtered_position_rmse_km
        csv.writerow(("evaluation_raw_rmse", "" if raw is None else raw, "km"))
        csv.writerow(("evaluation_filtered_rmse", "" if filtered is None else filtered, "km"))
        csv.writerow(("evaluation_rmse_improvement", "" if raw is None or filtered is None else raw - filtered, "km"))
        sizes = evidence.evaluation.sizes
        csv.writerow(("evaluation_size_coverage", "" if sizes is None or sizes.coverage_fraction is None else sizes.coverage_fraction, "fraction"))
        for event in evidence.evaluation.conjunctions.events:
            csv.writerow((f"{event.event_id}_tca_error", "" if event.tca_error_sim_s is None else event.tca_error_sim_s, "s"))
            csv.writerow((f"{event.event_id}_miss_error", "" if event.miss_distance_error_km is None else event.miss_distance_error_km, "km"))
            csv.writerow((f"{event.event_id}_detection_lead", "" if event.truth_detection_lead_time_sim_s is None else event.truth_detection_lead_time_sim_s, "s"))
    return output.getvalue()


def incident_html(report: IncidentEvidence) -> str:
    detail = report.event
    event = detail.summary
    size = detail.size_estimate
    comm = report.mission.communication
    track = report.mission.tracking
    config = detail.config
    def value(item: object) -> str:
        if isinstance(item, float):
            return f"{item:.2f}"
        return escape("—" if item is None else str(item))
    revisions = "".join(
        f"<tr><td>{item.revision}</td><td>{value(item.at_utc.isoformat())}</td><td>{value(item.kind)}</td>"
        f"<td>{value(item.band.value)}</td><td>{value(item.state.value)}</td><td>{value(item.reason)}</td></tr>"
        for item in report.revisions.entries
    )
    size_text = (
        f"{size.diameter_min_m:.3f}–{size.diameter_max_m:.3f} m from {size.evidence_count} delivered brightness samples; "
        f"{'stale' if size.stale else 'current'}. Assumed reflectivity {size.reflectivity_min:.2f}–{size.reflectivity_max:.2f}; "
        f"signal ±{size.signal_sigma_multiplier:g}σ, range ±{size.range_sigma_multiplier:g}σ."
        if size and size.evidence_count else "No delivered size evidence"
    )
    evaluation = ""
    if report.mission.evaluation is not None:
        metrics = report.mission.evaluation.metrics
        match = next((item for item in report.mission.evaluation.conjunctions.events if item.event_id == event.event_id), None)
        evaluation = (
            "<section><h2>Evaluation only</h2>"
            f"<p>Raw / filtered position RMSE: {value(metrics.raw_position_rmse_km)} / {value(metrics.filtered_position_rmse_km)} km.</p>"
            f"<p>TCA error: {value(match.tca_error_sim_s if match else None)} s; miss error: "
            f"{value(match.miss_distance_error_km if match else None)} km; true detection lead: "
            f"{value(match.truth_detection_lead_time_sim_s if match else None)} s.</p></section>"
        )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><link rel="icon" href="/icon.svg" type="image/svg+xml"><title>Incident {value(event.event_id)}</title>
<style>body{{font:12px system-ui,sans-serif;color:#142330;max-width:850px;margin:25px auto;padding:0 18px}}
h1{{font-size:22px;margin:0 0 8px}}h2{{font-size:15px;margin:15px 0 8px;border-bottom:1px solid #a8b7c4;padding-bottom:4px}}
p{{margin:5px 0;line-height:1.3}}.meta{{color:#526b78}}table{{width:100%;border-collapse:collapse;font-size:11px}}th,td{{padding:5px;border:1px solid #cad5de;text-align:left;vertical-align:top}}
.grid{{display:grid;grid-template-columns:1fr 1fr;gap:1px 15px}}.disclaimer{{margin-top:15px;padding:10px;border:1px solid #9a6532;background:#fff3df;break-inside:avoid}}
@media print{{body{{margin:0;max-width:none;padding:0}}@page{{size:A4;margin:15mm}}section,table{{break-inside:avoid}}}}</style></head><body>
<h1>ORBITAL SENTINEL / INCIDENT REPORT</h1><p class="meta">{value(event.event_id)} · Scenario UTC {value(report.scenario_time_utc.isoformat())}</p>
<section><h2>Prediction</h2><div class="grid"><p>Pair: {value(event.protected_id)} ↔ {value(event.debris_id)}</p>
<p>Risk: {value(event.band.value)} / {value(event.state.value)}</p><p>TCA: {value(event.tca_utc.isoformat())}</p>
<p>First detection lead: {event.first_detection_lead_time_sim_s:.2f} simulated s</p>
<p>Nominal / guarded miss: {event.miss_distance_km:.3f} / {event.guarded_miss_distance_km:.3f} km</p>
<p>Relative speed: {event.relative_speed_km_s:.4f} km/s</p><p>Combined position σ: {event.combined_position_sigma_km:.3f} km</p></div></section>
<section><h2>Debris size evidence</h2><p>{value(size_text)}</p></section>
<section><h2>Communication and tracking</h2><div class="grid"><p>Observation-to-ground age mean / p50 / p95: {value(comm.delay_mean_ms)} / {value(comm.delay_p50_ms)} / {value(comm.delay_p95_ms)} ms</p>
<p>Transport p50 / p95: {value(comm.transport_p50_ms)} / {value(comm.transport_p95_ms)} ms; recovery age p50 / p95: {value(comm.recovery_age_p50_ms)} / {value(comm.recovery_age_p95_ms)} ms</p>
<p>Last outage: {value(comm.last_outage_duration_s)} s (wall clock)</p>
<p>Peak queue: {comm.peak_queue_depth}; recovery: {value(comm.last_recovery_duration_s)} s</p>
<p>Delivered / dropped / duplicates: {comm.delivered} / {comm.dropped} / {comm.duplicates}</p>
<p>Tracks confirmed / coasting / lost: {track.confirmed} / {track.coasting} / {track.lost}</p>
<p>Accepted / rejected: {track.accepted} / {track.rejected}</p></div></section>
<section><h2>Demonstration thresholds</h2><p>Broad nominal screen ≤{config.screen_distance_km:g} km; warning ≤{config.medium_guarded_miss_km:g} km;
High ≤{config.high_guarded_miss_km:g} km and lead ≤{config.high_lead_sim_s:g} s;
Critical ≤{config.critical_guarded_miss_km:g} km and lead ≤{config.critical_lead_sim_s:g} s.
Guarded miss subtracts at most {config.max_uncertainty_allowance_km:g} km.</p></section>
<section><h2>Revision history</h2><table><thead><tr><th>#</th><th>UTC</th><th>Change</th><th>Band</th><th>State</th><th>Reason</th></tr></thead><tbody>{revisions}</tbody></table></section>
{evaluation}<p class="disclaimer">{value(report.disclaimer)} Synthetic brightness and reflectivity assumptions limit size estimates.</p></body></html>"""
