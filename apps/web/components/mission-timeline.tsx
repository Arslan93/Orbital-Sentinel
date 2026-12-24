"use client";

import type { ConjunctionHistory, ConjunctionSummary, LinkState, MissionEvidence, RiskBand } from "@/lib/scenario";

const HORIZON_SECONDS = 570;

function clamp(value: number, min = 0, max = 1): number {
  return Math.max(min, Math.min(max, value));
}

function chartPath(values: number[], width = 100, height = 22): string {
  const peak = Math.max(1, ...values);
  return values.map((value, index) => {
    const x = values.length === 1 ? 0 : index * width / (values.length - 1);
    const y = height - clamp(value / peak) * (height - 2);
    return `${index ? "L" : "M"}${x.toFixed(2)},${y.toFixed(2)}`;
  }).join(" ");
}

function phaseFor(elapsed: number, linkState: LinkState | undefined): string {
  if (elapsed < 120) return "NORMAL";
  if (elapsed < 210) return "DEGRADED";
  if (elapsed < 300) return "OUTAGE";
  if (linkState === "RECOVERING" || elapsed < 390) return "RECOVERY";
  return "ENCOUNTER";
}

export function MissionTimeline({
  elapsed,
  linkState,
  queueDepth,
  evidence,
  history,
  epochUtc,
  conjunction,
}: {
  elapsed: number;
  linkState: LinkState | undefined;
  queueDepth: number;
  evidence: MissionEvidence | null;
  history: ConjunctionHistory | null;
  epochUtc: string | undefined;
  conjunction: ConjunctionSummary | undefined;
}) {
  const progress = clamp(elapsed / HORIZON_SECONDS);
  const cursor = `${(progress * 100).toFixed(2)}%`;
  const uncertainty = (evidence?.uncertainty_history ?? [])
    .filter((point) => point.object_id === "SAT-01")
    .slice(-24)
    .map((point) => point.position_sigma_km);
  const uncertaintyValues = uncertainty.length ? uncertainty : [8, 8, 8, 8];
  const queueValues = [0, 0, 1, Math.max(2, queueDepth * 0.35), Math.max(4, queueDepth), queueDepth, Math.max(0, queueDepth * 0.55), Math.max(0, queueDepth * 0.15)];
  const currentPhase = phaseFor(elapsed, linkState);
  const risk = conjunction?.band ?? "ACQUIRING";
  const epochMs = epochUtc ? new Date(epochUtc).getTime() : 0;
  const changes = (history?.entries ?? []).reduce<{ band: RiskBand; at: number }[]>((entries, entry) => {
    const previous = entries.at(-1);
    if (previous?.band === entry.band) return entries;
    const at = epochMs ? Math.max(0, (new Date(entry.at_utc).getTime() - epochMs) / 1000) : 0;
    entries.push({ band: entry.band, at });
    return entries;
  }, []);
  const riskSegments = changes.map((change, index) => ({
    ...change,
    duration: Math.max(1, (changes[index + 1]?.at ?? Math.max(elapsed, change.at + 1)) - change.at),
  }));
  const historyStart = changes[0]?.at ?? 0;

  return (
    <section className="mission-timeline" aria-label="Mission timeline">
      <div className="timeline-heading">
        <div><span className="eyebrow">MISSION TIMELINE</span><strong>{currentPhase}</strong></div>
        <div className="timeline-live-readout"><span>SIM +{Math.floor(elapsed).toString().padStart(3, "0")} S</span><b>{risk}</b></div>
      </div>

      <div className="phase-track" aria-label={`Current mission phase ${currentPhase}`}>
        <span className="phase-normal">NORMAL</span>
        <span className="phase-degraded">DEGRADED</span>
        <span className="phase-outage">OUTAGE</span>
        <span className="phase-recovery">RECOVERY</span>
        <span className="phase-critical">ENCOUNTER</span>
        <i className="timeline-cursor" style={{ left: cursor }} />
      </div>

      <div className="risk-track" aria-label={`Risk revision history, current band ${risk}`}>
        <span>RISK LEVEL</span>
        <div>
          {historyStart > 0 ? <i className="risk-acquiring" style={{ flexGrow: historyStart }}>ACQUIRING</i> : null}
          {riskSegments.map((segment) => <i key={`${segment.band}-${segment.at}`} aria-label={`${segment.band} from ${segment.at.toFixed(0)} simulated seconds`} className={`risk-${segment.band.toLowerCase()}`} style={{ flexGrow: segment.duration }}>{segment.duration >= 30 ? segment.band : ""}</i>)}
          {!riskSegments.length ? <i className="risk-acquiring" style={{ flexGrow: Math.max(1, elapsed) }}>ACQUIRING</i> : null}
        </div>
        <strong>{risk}</strong>
      </div>

      <div className="timeline-charts">
        <div className="timeline-chart-row queue-row">
          <span>QUEUE</span>
          <svg viewBox="0 0 100 24" preserveAspectRatio="none" role="img" aria-label={`Queue depth ${queueDepth}`}>
            <path d={chartPath(queueValues, 100, 22)} />
          </svg>
          <strong>{queueDepth.toString().padStart(2, "0")}</strong>
        </div>
        <div className="timeline-chart-row uncertainty-row">
          <span>UNCERTAINTY</span>
          <svg viewBox="0 0 100 24" preserveAspectRatio="none" role="img" aria-label="SAT-01 position uncertainty history">
            <path d={chartPath(uncertaintyValues, 100, 22)} />
          </svg>
          <strong>{uncertaintyValues.at(-1)?.toFixed(1) ?? "—"} KM</strong>
        </div>
        <i className="timeline-cursor chart-cursor" style={{ left: cursor }} />
      </div>

      <div className="timeline-axis" aria-hidden="true">
        <span>00:00</span><span>02:00</span><span>03:30</span><span>05:00</span><span>06:30</span><span>09:30</span>
      </div>
    </section>
  );
}
