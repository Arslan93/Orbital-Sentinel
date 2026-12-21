"""Store-and-forward path from simulator samples to validated ground data."""

from collections import deque
from dataclasses import dataclass
from datetime import datetime
from heapq import heappop, heappush
from threading import RLock
from time import monotonic
from typing import Any, Callable

import numpy as np
from pydantic import ValidationError

from .models import (
    CommunicationEvent,
    CommunicationEventList,
    CommunicationMetrics,
    ConjunctionConfig,
    ConjunctionDetail,
    ConjunctionHistory,
    ConjunctionList,
    ConjunctionMetrics,
    EvaluationSnapshot,
    IncidentEvidence,
    LegacyObservationResponse,
    LinkConfig,
    LinkMode,
    LinkState,
    LinkStatus,
    MissionEvidence,
    Observation,
    ObservationEnvelope,
    ScenarioSnapshot,
    SimulationClock,
    TrackHistory,
    TrackMetrics,
    TrackRejectionList,
    SizeEstimate,
    SizeEstimateList,
    UncertaintyPoint,
)
from .simulation import OBSERVATION_STEP_SIM_S, ScenarioEngine
from .tracker import TrackManager
from .evaluation import TruthEvaluator
from .conjunction import ConjunctionService
from .size import SizeEstimator


@dataclass(frozen=True)
class _QueuedPacket:
    sequence_number: int
    observation_id: str
    wire_payload: dict[str, Any]
    observed_wall: float


class GroundIngestion:
    """Validate wire payloads, reject duplicate IDs and retain newest samples."""

    def __init__(
        self,
        scenario_id: str,
        allowed_object_ids: set[str],
        on_accepted: Callable[[ObservationEnvelope], None] | None = None,
    ) -> None:
        self._scenario_id = scenario_id
        self._allowed_object_ids = allowed_object_ids
        self._seen_ids: set[str] = set()
        self.latest: dict[str, Observation] = {}
        self.last_contact_utc: datetime | None = None
        self._on_accepted = on_accepted

    def ingest(self, wire_payload: dict[str, Any], received_at_utc: datetime) -> str:
        try:
            envelope = ObservationEnvelope.model_validate(wire_payload)
        except ValidationError:
            return "invalid"

        observation = envelope.observation
        expected_id = f"{self._scenario_id}:{observation.object_id}:{observation.sample_id}"
        if observation.object_id not in self._allowed_object_ids or envelope.observation_id != expected_id:
            return "invalid"
        if envelope.observation_id in self._seen_ids:
            return "duplicate"

        self._seen_ids.add(envelope.observation_id)
        current = self.latest.get(observation.object_id)
        if current is None or observation.sample_id > current.sample_id:
            self.latest[observation.object_id] = observation
        self.last_contact_utc = received_at_utc
        if self._on_accepted is not None:
            self._on_accepted(envelope)
        return "accepted"


class MissionPipeline:
    """Simulator → onboard queue → link → ground ingestion → public view."""

    def __init__(
        self,
        engine: ScenarioEngine | None = None,
        monotonic_source: Callable[[], float] = monotonic,
    ) -> None:
        self.engine = engine or ScenarioEngine(monotonic_source=monotonic_source)
        self._evaluator = TruthEvaluator(self.engine)
        self.conjunctions = ConjunctionService(self.engine.scenario.objects)
        self._monotonic_source = monotonic_source
        self._lock = RLock()
        self._config = LinkConfig()
        self._state = LinkState.UP
        self._queue: deque[_QueuedPacket] = deque()
        self._in_flight: list[tuple[float, int, _QueuedPacket, float, float, bool]] = []
        object_ids = {obj.object_id for obj in self.engine.scenario.objects}
        self.tracker = TrackManager(object_ids)
        self.sizes = SizeEstimator(object_ids - {"SAT-01"})
        self._ground = GroundIngestion(
            self.engine.scenario.scenario_id,
            object_ids,
            self._accept_ground,
        )
        self._last_tick = -1
        self._next_sequence = 1
        self._transmission_order = 0
        self._last_wall = monotonic_source()
        self._recovery_credit = 0.0
        self._generated = 0
        self._delivered = 0
        self._dropped = 0
        self._duplicates = 0
        self._invalid = 0
        self._last_latency_ms: float | None = None
        self._delays_ms: list[float] = []
        self._transport_delays_ms: list[float] = []
        self._recovery_ages_ms: list[float] = []
        self._outage_started_wall: float | None = None
        self._last_outage_duration_s: float | None = None
        self._peak_queue_depth = 0
        self._recovery_started_wall: float | None = None
        self._last_recovery_duration_s: float | None = None
        self._events: deque[CommunicationEvent] = deque(maxlen=100)
        self._next_event_id = 1
        self.snapshot()  # Seed tick zero through the link, not into ground directly.

    def _accept_ground(self, envelope: ObservationEnvelope) -> None:
        self.tracker.accept(envelope)
        self.sizes.accept(envelope)

    def _event(
        self,
        kind: str,
        message: str,
        clock: SimulationClock,
        packet: _QueuedPacket | None = None,
    ) -> None:
        self._events.append(CommunicationEvent(
            event_id=self._next_event_id,
            at_utc=clock.scenario_time_utc,
            kind=kind,
            message=message,
            sequence_number=packet.sequence_number if packet else None,
            observation_id=packet.observation_id if packet else None,
        ))
        self._next_event_id += 1

    def _append_onboard(self, packet: _QueuedPacket, clock: SimulationClock) -> None:
        if len(self._queue) >= self._config.max_queue_size:
            evicted = self._queue.popleft()
            self._dropped += 1
            self._event("QUEUE_OVERFLOW", "Oldest onboard observation evicted", clock, evicted)
        self._queue.append(packet)

    def _enqueue_tick(self, tick: int, clock: SimulationClock, now: float) -> None:
        observed_wall = now - max(0.0, clock.elapsed_sim_seconds - tick * OBSERVATION_STEP_SIM_S) / clock.speed
        for observation in self.engine.observations_for_tick(tick):
            observation_id = (
                f"{self.engine.scenario.scenario_id}:{observation.object_id}:{observation.sample_id}"
            )
            envelope = ObservationEnvelope(
                observation_id=observation_id,
                sequence_number=self._next_sequence,
                observation=observation,
            )
            packet = _QueuedPacket(
                sequence_number=self._next_sequence,
                observation_id=observation_id,
                wire_payload=envelope.model_dump(mode="json", by_alias=True),
                observed_wall=observed_wall,
            )
            self._next_sequence += 1
            self._generated += 1
            self._append_onboard(packet, clock)

    def _effective_link(self) -> tuple[float, float, float]:
        if self._state == LinkState.DEGRADED:
            return (
                max(500.0, self._config.latency_ms * 3),
                max(100.0, self._config.jitter_ms * 3),
                max(0.3, self._config.packet_loss_rate),
            )
        return (
            self._config.latency_ms,
            self._config.jitter_ms,
            self._config.packet_loss_rate,
        )

    def _transmit(self, packet: _QueuedPacket, now: float, clock: SimulationClock) -> None:
        base_latency, jitter, loss_rate = self._effective_link()
        rng = np.random.default_rng(np.random.SeedSequence([
            self.engine.scenario.seed, packet.sequence_number, 7703,
        ]))
        loss_draw, duplicate_draw, jitter_draw = rng.random(3)
        if loss_draw < loss_rate:
            self._dropped += 1
            self._event("PACKET_DROPPED", "Observation lost in transit", clock, packet)
            return

        latency_ms = max(0.0, base_latency + (jitter_draw * 2 - 1) * jitter)
        due = now + latency_ms / 1000.0
        self._transmission_order += 1
        flight = (due, self._transmission_order, packet, latency_ms, now, self._state == LinkState.RECOVERING)
        heappush(self._in_flight, flight)
        if duplicate_draw < self._config.duplicate_rate:
            self._transmission_order += 1
            heappush(self._in_flight, (due, self._transmission_order, packet, latency_ms, now, self._state == LinkState.RECOVERING))

    def _deliver_due(self, now: float, clock: SimulationClock) -> None:
        accepted = 0
        while self._in_flight and self._in_flight[0][0] <= now:
            _, _, packet, latency_ms, sent_wall, recovering = heappop(self._in_flight)
            result = self._ground.ingest(packet.wire_payload, clock.scenario_time_utc)
            if result == "accepted":
                self._delivered += 1
                self._last_latency_ms = latency_ms
                self._delays_ms.append(max(0.0, (now - packet.observed_wall) * 1000))
                self._transport_delays_ms.append(max(0.0, (now - sent_wall) * 1000))
                if recovering:
                    self._recovery_ages_ms.append(max(0.0, (now - packet.observed_wall) * 1000))
                accepted += 1
            elif result == "duplicate":
                self._duplicates += 1
                self._event("DUPLICATE_REJECTED", "Ground ignored repeated observationId", clock, packet)
            else:
                self._invalid += 1
                self._event("SCHEMA_REJECTED", "Ground rejected invalid observation", clock, packet)
        if accepted:
            self._event("DELIVERED", f"Ground accepted {accepted} observation(s)", clock)

    def _dispatch(self, now: float, clock: SimulationClock) -> None:
        if self._state == LinkState.RECOVERING:
            self._recovery_credit += max(0.0, now - self._last_wall) * self._config.recovery_rate_per_s
            allowance = int(self._recovery_credit)
            self._recovery_credit -= allowance
        else:
            allowance = len(self._queue)
        for _ in range(min(allowance, len(self._queue))):
            self._transmit(self._queue.popleft(), now, clock)

    def _advance_locked(self) -> SimulationClock:
        clock = self.engine.clock()
        now = self._monotonic_source()
        current_tick = int(clock.elapsed_sim_seconds // OBSERVATION_STEP_SIM_S)
        new_ticks = current_tick - self._last_tick
        for tick in range(self._last_tick + 1, current_tick + 1):
            self._enqueue_tick(tick, clock, now)
        self._last_tick = current_tick
        if new_ticks and self._state == LinkState.DOWN:
            self._event("BUFFERED", f"Onboard buffered {new_ticks * len(self.engine.scenario.objects)} observation(s)", clock)

        if self._state != LinkState.DOWN:
            self._deliver_due(now, clock)
            self._dispatch(now, clock)
            self._deliver_due(now, clock)
            if self._state == LinkState.RECOVERING and not self._queue and not self._in_flight:
                self._state = LinkState.UP
                if self._recovery_started_wall is not None:
                    self._last_recovery_duration_s = max(0.0, now - self._recovery_started_wall)
                    self._recovery_started_wall = None
                self._recovery_credit = 0.0
                self._event("RECOVERED", "Backlog drained; link is UP", clock)
        self._peak_queue_depth = max(self._peak_queue_depth, len(self._queue))
        self._last_wall = now
        return clock

    def _status_locked(self, clock: SimulationClock) -> LinkStatus:
        newest = max(
            (observation.observed_at_utc for observation in self._ground.latest.values()),
            default=None,
        )
        data_age = max(0.0, (clock.scenario_time_utc - newest).total_seconds()) if newest else None
        return LinkStatus(
            state=self._state,
            config=self._config,
            queue_depth=len(self._queue),
            in_flight=len(self._in_flight),
            last_contact_utc=self._ground.last_contact_utc,
            data_age_sim_s=data_age,
            last_latency_ms=self._last_latency_ms,
            generated=self._generated,
            delivered=self._delivered,
            dropped=self._dropped,
            duplicates=self._duplicates,
            invalid=self._invalid,
        )

    def _snapshot_locked(self, clock: SimulationClock) -> ScenarioSnapshot:
        tracks = self.tracker.summaries(
            tuple(obj.object_id for obj in self.engine.scenario.objects),
            clock.scenario_time_utc,
        )
        active_conjunctions = self.conjunctions.update(tracks, clock.scenario_time_utc)
        return ScenarioSnapshot(
            scenario=self.engine.scenario,
            clock=clock,
            observations=tuple(
                self._ground.latest[obj.object_id]
                for obj in self.engine.scenario.objects
                if obj.object_id in self._ground.latest
            ),
            link=self._status_locked(clock),
            tracks=tracks,
            active_conjunctions=active_conjunctions,
            size_estimates=self.sizes.summaries(clock.scenario_time_utc),
        )

    def snapshot(self) -> ScenarioSnapshot:
        with self._lock:
            return self._snapshot_locked(self._advance_locked())

    def link_status(self) -> LinkStatus:
        with self._lock:
            return self._status_locked(self._advance_locked())

    def events(self) -> CommunicationEventList:
        with self._lock:
            self._advance_locked()
            return CommunicationEventList(events=tuple(self._events))

    def track_history(self, object_id: str) -> TrackHistory | None:
        with self._lock:
            self._advance_locked()
            return self.tracker.history(object_id) if self.tracker.has_object(object_id) else None

    def track_rejections(self, object_id: str) -> TrackRejectionList | None:
        with self._lock:
            self._advance_locked()
            return self.tracker.rejections(object_id) if self.tracker.has_object(object_id) else None

    def track_metrics(self) -> TrackMetrics:
        with self._lock:
            clock = self._advance_locked()
            return self.tracker.metrics(
                tuple(obj.object_id for obj in self.engine.scenario.objects),
                clock.scenario_time_utc,
            )

    def evaluation(self) -> EvaluationSnapshot:
        with self._lock:
            clock = self._advance_locked()
            self._snapshot_locked(clock)
            return self._evaluator.snapshot(
                self.tracker, self._ground.latest, clock,
                self.conjunctions.list().events, self.conjunctions.config,
                self.sizes.summaries(clock.scenario_time_utc),
            )

    def size_list(self) -> SizeEstimateList:
        with self._lock:
            clock = self._advance_locked()
            return SizeEstimateList(estimates=self.sizes.summaries(clock.scenario_time_utc))

    def size_detail(self, object_id: str) -> SizeEstimate | None:
        with self._lock:
            clock = self._advance_locked()
            return self.sizes.summary(object_id, clock.scenario_time_utc)

    def _communication_metrics_locked(self) -> CommunicationMetrics:
        delays = np.asarray(self._delays_ms, dtype=float)
        transport = np.asarray(self._transport_delays_ms, dtype=float)
        recovery = np.asarray(self._recovery_ages_ms, dtype=float)
        return CommunicationMetrics(
            delay_count=len(delays),
            delay_mean_ms=float(delays.mean()) if len(delays) else None,
            delay_p50_ms=float(np.percentile(delays, 50)) if len(delays) else None,
            delay_p95_ms=float(np.percentile(delays, 95)) if len(delays) else None,
            transport_p50_ms=float(np.percentile(transport, 50)) if len(transport) else None,
            transport_p95_ms=float(np.percentile(transport, 95)) if len(transport) else None,
            recovery_age_p50_ms=float(np.percentile(recovery, 50)) if len(recovery) else None,
            recovery_age_p95_ms=float(np.percentile(recovery, 95)) if len(recovery) else None,
            last_outage_duration_s=self._last_outage_duration_s,
            peak_queue_depth=self._peak_queue_depth,
            last_recovery_duration_s=self._last_recovery_duration_s,
            delivered=self._delivered,
            dropped=self._dropped,
            duplicates=self._duplicates,
        )

    def mission_evidence(self, include_evaluation: bool = False) -> MissionEvidence:
        with self._lock:
            clock = self._advance_locked()
            snapshot = self._snapshot_locked(clock)
            history = tuple(
                UncertaintyPoint(
                    object_id=obj.object_id,
                    observed_at_utc=entry.observed_at_utc,
                    position_sigma_km=entry.position_sigma_km,
                )
                for obj in self.engine.scenario.objects
                for entry in self.tracker.history(obj.object_id).entries
            )
            evaluation = self._evaluator.snapshot(
                self.tracker, self._ground.latest, clock,
                self.conjunctions.list().events, self.conjunctions.config,
                snapshot.size_estimates,
            ) if include_evaluation else None
            return MissionEvidence(
                scenario_time_utc=clock.scenario_time_utc,
                tracking=self.tracker.metrics(
                    tuple(obj.object_id for obj in self.engine.scenario.objects), clock.scenario_time_utc
                ),
                communication=self._communication_metrics_locked(),
                sizes=SizeEstimateList(estimates=snapshot.size_estimates),
                conjunctions=self.conjunctions.metrics(),
                uncertainty_history=history,
                evaluation=evaluation,
            )

    def incident_evidence(self, event_id: str, include_evaluation: bool = False) -> IncidentEvidence | None:
        with self._lock:
            detail = self.conjunction_detail(event_id)
            history = self.conjunctions.history(event_id)
            if detail is None or history is None:
                return None
            mission = self.mission_evidence(include_evaluation)
            return IncidentEvidence(
                scenario_time_utc=mission.scenario_time_utc,
                event=detail,
                revisions=history,
                mission=mission,
                disclaimer="Demonstration estimates only; no operational collision probability or maneuver advice.",
            )

    def conjunction_list(self) -> ConjunctionList:
        with self._lock:
            self._snapshot_locked(self._advance_locked())
            return self.conjunctions.list()

    def conjunction_detail(self, event_id: str) -> ConjunctionDetail | None:
        with self._lock:
            clock = self._advance_locked()
            self._snapshot_locked(clock)
            detail = self.conjunctions.detail(event_id)
            return detail.model_copy(update={
                "size_estimate": self.sizes.summary(detail.summary.debris_id, clock.scenario_time_utc)
            }) if detail else None

    def conjunction_history(self, event_id: str) -> ConjunctionHistory | None:
        with self._lock:
            self._snapshot_locked(self._advance_locked())
            return self.conjunctions.history(event_id)

    def conjunction_metrics(self) -> ConjunctionMetrics:
        with self._lock:
            self._snapshot_locked(self._advance_locked())
            return self.conjunctions.metrics()

    def conjunction_config(self) -> ConjunctionConfig:
        with self._lock:
            return self.conjunctions.config

    def configure_conjunctions(self, config: ConjunctionConfig) -> ScenarioSnapshot:
        with self._lock:
            self.conjunctions.config = config
            return self._snapshot_locked(self._advance_locked())

    def acknowledge_conjunction(self, event_id: str) -> ConjunctionDetail | None:
        with self._lock:
            clock = self._advance_locked()
            self._snapshot_locked(clock)
            detail = self.conjunctions.acknowledge(event_id, clock.scenario_time_utc)
            return detail.model_copy(update={
                "size_estimate": self.sizes.summary(detail.summary.debris_id, clock.scenario_time_utc)
            }) if detail else None

    def control_link(self, mode: LinkMode) -> ScenarioSnapshot:
        target = {
            LinkMode.NORMAL: LinkState.UP,
            LinkMode.DEGRADED: LinkState.DEGRADED,
            LinkMode.OUTAGE: LinkState.DOWN,
            LinkMode.RECOVERY: LinkState.RECOVERING,
        }[mode]
        with self._lock:
            clock = self._advance_locked()
            if target != self._state:
                if target == LinkState.DOWN:
                    # In-flight transmissions return onboard; recovery will rate-limit them.
                    pending = {packet.sequence_number: packet for _, _, packet, _, _, _ in self._in_flight}
                    self._in_flight.clear()
                    self._queue = deque([
                        *sorted(pending.values(), key=lambda item: item.sequence_number),
                        *self._queue,
                    ])
                    while len(self._queue) > self._config.max_queue_size:
                        evicted = self._queue.popleft()
                        self._dropped += 1
                        self._event("QUEUE_OVERFLOW", "Oldest onboard observation evicted", clock, evicted)
                self._state = target
                if target == LinkState.DOWN:
                    self._outage_started_wall = self._monotonic_source()
                elif self._outage_started_wall is not None:
                    self._last_outage_duration_s = max(0.0, self._monotonic_source() - self._outage_started_wall)
                    self._outage_started_wall = None
                self._recovery_started_wall = self._monotonic_source() if target == LinkState.RECOVERING else None
                self._recovery_credit = 0.0
                self._event("STATE_CHANGED", f"Link state set to {target.value}", clock)
            return self._snapshot_locked(self._advance_locked())

    def configure(self, config: LinkConfig) -> LinkStatus:
        with self._lock:
            clock = self._advance_locked()
            self._config = config
            while len(self._queue) > config.max_queue_size:
                evicted = self._queue.popleft()
                self._dropped += 1
                self._event("QUEUE_OVERFLOW", "Oldest onboard observation evicted", clock, evicted)
            self._event("CONFIG_CHANGED", "Link parameters updated", clock)
            return self._status_locked(self._advance_locked())

    def start_scenario(self, stop_at_sim_s: float | None = None) -> ScenarioSnapshot:
        with self._lock:
            self._advance_locked()
            self.engine.start(stop_at_sim_s)
            return self._snapshot_locked(self._advance_locked())

    def pause_scenario(self) -> ScenarioSnapshot:
        with self._lock:
            self._advance_locked()
            self.engine.pause()
            return self._snapshot_locked(self._advance_locked())

    def reset_scenario(self) -> ScenarioSnapshot:
        with self._lock:
            self.engine.reset()
            self.conjunctions = ConjunctionService(self.engine.scenario.objects)
            self._config = LinkConfig()
            self._state = LinkState.UP
            self._queue.clear()
            self._in_flight.clear()
            object_ids = {obj.object_id for obj in self.engine.scenario.objects}
            self.tracker = TrackManager(object_ids)
            self.sizes = SizeEstimator(object_ids - {"SAT-01"})
            self._ground = GroundIngestion(
                self.engine.scenario.scenario_id,
                object_ids,
                self._accept_ground,
            )
            self._last_tick = -1
            self._next_sequence = 1
            self._transmission_order = 0
            self._last_wall = self._monotonic_source()
            self._recovery_credit = 0.0
            self._generated = self._delivered = self._dropped = self._duplicates = self._invalid = 0
            self._last_latency_ms = None
            self._delays_ms.clear()
            self._transport_delays_ms.clear()
            self._recovery_ages_ms.clear()
            self._outage_started_wall = None
            self._last_outage_duration_s = None
            self._peak_queue_depth = 0
            self._recovery_started_wall = None
            self._last_recovery_duration_s = None
            self._events.clear()
            self._next_event_id = 1
            snapshot = self._snapshot_locked(self._advance_locked())
            self._events.clear()  # Reset clears prior communication history.
            self._next_event_id = 1
            return snapshot

    def legacy_observation(self) -> LegacyObservationResponse | None:
        snapshot = self.snapshot()
        observation = next(
            (item for item in snapshot.observations if item.object_id == "SAT-01"), None,
        )
        if observation is None:
            return None
        return LegacyObservationResponse(
            object_id=observation.object_id,
            sample_id=observation.sample_id,
            observed_at=observation.observed_at_utc,
            position_km=observation.measured_state.position_km,
            noise_sigma_km=observation.position_sigma_km,
        )
