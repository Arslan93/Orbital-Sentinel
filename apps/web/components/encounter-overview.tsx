"use client";

import type { ConjunctionDetail } from "@/lib/scenario";

function EncounterDiagram({ detail }: { detail: ConjunctionDetail }) {
  const { summary, evidence } = detail;
  const relativeVelocity = evidence.debris_velocity_km_s.map((value, index) => value - evidence.protected_velocity_km_s[index]);
  const speed = Math.hypot(...relativeVelocity);

  return (
    <div className="approach-diagram">
      <div className="approach-diagram-heading"><span>RELATIVE ENCOUNTER</span><span>SCHEMATIC · NOT TO SCALE</span></div>
      <svg viewBox="0 0 620 255" role="img" aria-label={`${summary.protected_id} and ${summary.debris_id} at closest approach, predicted miss ${summary.miss_distance_km.toFixed(2)} kilometres`}>
        <defs>
          <marker id="approach-arrow-cyan" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10" fill="none" stroke="#65dce6" strokeWidth="1.5" /></marker>
          <marker id="approach-arrow-amber" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10" fill="none" stroke="#ffbd73" strokeWidth="1.5" /></marker>
        </defs>
        <circle cx="315" cy="121" r="103" fill="rgba(255,157,95,.12)" />
        <circle cx="315" cy="121" r="62" fill="rgba(101,220,230,.15)" />
        <path d="M18 73 C126 94 213 106 315 103 S497 94 600 103" fill="none" stroke="#65dce6" strokeWidth="3" markerEnd="url(#approach-arrow-cyan)" />
        <path d="M18 157 C130 168 209 150 315 140 S501 153 600 158" fill="none" stroke="#ffbd73" strokeWidth="3" strokeDasharray="13 9" markerEnd="url(#approach-arrow-amber)" />
        <circle cx="315" cy="103" r="10" fill="#65dce6" stroke="#14242d" strokeWidth="2" />
        <circle cx="315" cy="140" r="10" fill="#ffbd73" stroke="#14242d" strokeWidth="2" />
        <path d="M315 115 V129" stroke="#ffffff" strokeWidth="2" />
        <path d="M309 119 L315 113 L321 119 M309 125 L315 131 L321 125" fill="none" stroke="#ffffff" strokeWidth="1.6" />
        <path d="M327 121 H372" stroke="#ffffff" strokeWidth="1.4" />
        <rect x="372" y="101" width="183" height="48" rx="5" fill="#17232b" stroke="#92a2a9" />
        <text x="384" y="120" fill="#b9cbd3" fontSize="11">PREDICTED MISS</text>
        <text x="384" y="140" fill="#f7f8f8" fontSize="20" fontWeight="700">{summary.miss_distance_km.toFixed(2)} km</text>
        <text x="24" y="48" fill="#adf1f3" fontSize="13">{summary.protected_id} · PROTECTED</text>
        <text x="24" y="190" fill="#ffd09b" fontSize="13">{summary.debris_id} · DEBRIS</text>
        <text x="24" y="239" fill="#aebfc7" fontSize="11">Relative speed {speed.toFixed(3)} km/s · closest approach from ground tracks</text>
      </svg>
      <div className="approach-legend"><span><i className="protected" />PROTECTED TRACK</span><span><i className="hazard" />DEBRIS TRACK</span><span><i className="uncertainty" />POSITION UNCERTAINTY</span><span><i className="demo-band" />DEMO SCREENING CONTEXT</span></div>
    </div>
  );
}

export function EncounterOverview({ detail, connected }: { detail: ConjunctionDetail | null; connected: boolean }) {
  const summary = detail?.summary;
  const past = summary?.state === "CLEARED" || summary?.state === "PASSED";
  return (
    <section className={`encounter-overview ${summary ? `band-${summary.band.toLowerCase()}` : ""} ${past ? "is-past" : ""}`} aria-label="Closest approach overview">
      <div className="encounter-intro">
        <div>
          <h2>Closest approach</h2>
          <p>{summary ? `${summary.protected_id} and ${summary.debris_id} · ${past ? "recorded ground assessment" : "based on delivered ground tracks"}` : "Ground tracking → pair screening → encounter warning"}</p>
        </div>
        {summary ? <span className="encounter-band">{summary.band} · {summary.state}</span> : <span className="encounter-band awaiting">{connected ? "SCANNING" : "OFFLINE"}</span>}
      </div>
      {detail && summary ? (
        <>
          {past ? <p className="encounter-past-note">PAST ENCOUNTER · The figures below are from the last screened assessment, not a current warning.</p> : null}
          <EncounterDiagram detail={detail} />
          <div className="encounter-primary-stats">
            <div><span>{past ? "LAST PREDICTED TCA" : "TIME TO CLOSEST APPROACH"}</span><strong>{past ? new Date(summary.tca_utc).toISOString().slice(0, 19).replace("T", " ") : `+${Math.round(summary.seconds_to_tca)}`} <small>{past ? "UTC" : "SIM S"}</small></strong></div>
            <div><span>PREDICTED MISS</span><strong>{summary.miss_distance_km.toFixed(2)} <small>KM</small></strong></div>
          </div>
          <div className="encounter-secondary-stats">
            <span>Combined position uncertainty <strong>σ {summary.combined_position_sigma_km.toFixed(2)} km</strong></span>
            <span>Guarded miss <strong>{summary.guarded_miss_distance_km.toFixed(2)} km</strong></span>
          </div>
          <p className="encounter-explanation"><strong>{past ? "Last screened assessment:" : "Why this pair matters:"}</strong> {past ? "The estimated tracks predicted" : "The estimated tracks pass"} {summary.miss_distance_km.toFixed(2)} km {past ? "nominal miss" : `apart in ${Math.round(summary.seconds_to_tca)} simulated seconds`}. The demo compared a guarded miss of {summary.guarded_miss_distance_km.toFixed(2)} km with the TCA lead and assigned {summary.band}. {summary.stale ? "Track input was stale. " : ""}This is not an operational collision probability.</p>
        </>
      ) : (
        <div className="encounter-waiting">
          <div className="waiting-orbits" aria-hidden="true"><i className="protected" /><i className="hazard" /></div>
          <h3>{connected ? "No screened encounter yet" : "Waiting for the ground link"}</h3>
          <p>When confirmed tracks pass the broad screen, this panel will show their closest approach, miss distance, uncertainty and the reason for the demo alert.</p>
          <div className="encounter-steps"><span>01 <b>TRACK</b></span><span>02 <b>COMPARE</b></span><span>03 <b>ALERT</b></span></div>
        </div>
      )}
    </section>
  );
}
