from copy import deepcopy

from app.communication import GroundIngestion, MissionPipeline
from app.models import LinkConfig, LinkMode, LinkState, ObservationEnvelope
from app.simulation import ScenarioEngine


class FakeMonotonic:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def make_pipeline() -> tuple[MissionPipeline, FakeMonotonic]:
    wall = FakeMonotonic()
    return MissionPipeline(ScenarioEngine(monotonic_source=wall), wall), wall


def test_outage_buffers_sequence_numbered_samples_and_ground_stays_stale() -> None:
    pipeline, wall = make_pipeline()
    initial = pipeline.snapshot()
    assert initial.link.delivered == len(initial.observations) == 10
    pipeline.control_link(LinkMode.OUTAGE)
    wall.advance(3)
    down = pipeline.snapshot()

    assert down.link.state == LinkState.DOWN
    assert down.link.queue_depth == 30
    assert down.link.generated == 40
    assert down.link.delivered == 10
    assert down.link.dropped == 0
    assert down.link.data_age_sim_s == 90
    assert down.link.last_contact_utc == initial.link.last_contact_utc
    assert down.observations == initial.observations
    assert [packet.sequence_number for packet in pipeline._queue] == list(range(11, 41))
    assert any(event.kind == "BUFFERED" for event in pipeline.events().events)


def test_recovery_drains_backlog_at_configured_rate() -> None:
    pipeline, wall = make_pipeline()
    pipeline.control_link(LinkMode.OUTAGE)
    wall.advance(3)
    pipeline.snapshot()
    pipeline.pause_scenario()  # Freeze generation so only recovery drains the queue.
    pipeline.configure(LinkConfig(recovery_rate_per_s=5))
    recovering = pipeline.control_link(LinkMode.RECOVERY)
    assert recovering.link.state == LinkState.RECOVERING
    assert recovering.link.queue_depth == 30

    wall.advance(1)
    first = pipeline.snapshot()
    assert first.link.queue_depth == 25
    assert first.link.delivered == 15
    assert first.link.state == LinkState.RECOVERING
    assert first.link.data_age_sim_s == 60

    for _ in range(5):
        wall.advance(1)
        final = pipeline.snapshot()
    assert final.link.queue_depth == 0
    assert final.link.delivered == 40
    assert final.link.state == LinkState.UP
    assert final.link.data_age_sim_s == 0
    assert any(event.kind == "RECOVERED" for event in pipeline.events().events)


def test_seeded_delay_loss_and_duplicates_replay_exactly() -> None:
    first, first_wall = make_pipeline()
    second, second_wall = make_pipeline()
    config = LinkConfig(latency_ms=1000, jitter_ms=0, packet_loss_rate=0.5, duplicate_rate=1)
    first.configure(config)
    second.configure(config)

    first_wall.advance(1)
    second_wall.advance(1)
    before_due = first.snapshot()
    assert before_due == second.snapshot()
    assert before_due.link.delivered == 10  # New packets have not crossed the link yet.
    assert before_due.link.dropped == 1
    assert before_due.link.in_flight == 18

    first_wall.advance(1)
    second_wall.advance(1)
    after_due = first.snapshot()
    assert after_due == second.snapshot()
    assert first.events() == second.events()
    assert after_due.link.delivered == 19
    assert after_due.link.dropped == 6
    assert after_due.link.duplicates == 9
    assert after_due.link.last_latency_ms == 1000
    assert after_due.link.invalid == 0


def test_ground_validates_payload_deduplicates_id_and_never_regresses_latest() -> None:
    engine = ScenarioEngine()
    ground = GroundIngestion("silent-shard", {"SAT-01"})
    first = engine.observations_for_tick(0)[0]
    second = engine.observations_for_tick(1)[0]
    first_wire = ObservationEnvelope(
        observation_id="silent-shard:SAT-01:1", sequence_number=1, observation=first,
    ).model_dump(mode="json", by_alias=True)
    second_wire = ObservationEnvelope(
        observation_id="silent-shard:SAT-01:2", sequence_number=11, observation=second,
    ).model_dump(mode="json", by_alias=True)
    malformed = deepcopy(first_wire)
    malformed["observation"]["measured_state"]["position_km"] = [1, 2]
    wrong_id = deepcopy(first_wire)
    wrong_id["observationId"] = "silent-shard:SAT-01:999"

    assert ground.ingest(malformed, first.observed_at_utc) == "invalid"
    assert ground.ingest(wrong_id, first.observed_at_utc) == "invalid"
    assert ground.ingest(second_wire, second.observed_at_utc) == "accepted"
    assert ground.ingest(first_wire, second.observed_at_utc) == "accepted"
    assert ground.ingest(second_wire, second.observed_at_utc) == "duplicate"
    assert ground.latest["SAT-01"] == second


def test_max_queue_overflow_and_reset_clear_communication_state() -> None:
    pipeline, wall = make_pipeline()
    pipeline.configure(LinkConfig(max_queue_size=15))
    pipeline.control_link(LinkMode.OUTAGE)
    wall.advance(3)
    overflowed = pipeline.snapshot()
    assert overflowed.link.queue_depth == 15
    assert overflowed.link.dropped == 15
    assert [packet.sequence_number for packet in pipeline._queue] == list(range(26, 41))

    reset = pipeline.reset_scenario()
    assert reset.link.state == LinkState.UP
    assert reset.link.config == LinkConfig()
    assert reset.link.queue_depth == reset.link.in_flight == 0
    assert reset.link.generated == reset.link.delivered == 10
    assert reset.link.dropped == reset.link.duplicates == reset.link.invalid == 0
    assert pipeline.events().events == ()
    assert pipeline.reset_scenario() == reset
