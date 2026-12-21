"""Explicit evaluation boundary. Only this module reads simulator truth."""

from datetime import timedelta
from math import sqrt

import numpy as np

from .models import (
    ConjunctionConfig,
    ConjunctionEvaluation,
    ConjunctionEvaluationList,
    ConjunctionSummary,
    EvaluationMetrics,
    EvaluationOverlay,
    EvaluationSnapshot,
    Observation,
    SimulationClock,
    SizeEstimate,
    SizeEvaluation,
    SizeEvaluationEntry,
)
from .simulation import ScenarioEngine
from .tracker import TrackManager


class TruthEvaluator:
    def __init__(self, engine: ScenarioEngine) -> None:
        self._engine = engine

    def snapshot(
        self,
        tracker: TrackManager,
        latest_ground: dict[str, Observation],
        clock: SimulationClock,
        conjunctions: tuple[ConjunctionSummary, ...] = (),
        conjunction_config: ConjunctionConfig | None = None,
        size_estimates: tuple[SizeEstimate, ...] = (),
    ) -> EvaluationSnapshot:
        raw_squared = 0.0
        filtered_squared = 0.0
        count = 0
        for obj in self._engine.scenario.objects:
            for entry in tracker.history(obj.object_id).entries:
                elapsed = (entry.observed_at_utc - self._engine.scenario.epoch_utc).total_seconds()
                truth = np.asarray(self._engine._truth_state(obj.object_id, elapsed).position_km)
                measurement = np.asarray(entry.measurement_position_km)
                estimate = np.asarray(entry.estimated_state.position_km)
                raw_squared += float(np.sum((measurement - truth) ** 2))
                filtered_squared += float(np.sum((estimate - truth) ** 2))
                count += 1

        overlays = tuple(
            EvaluationOverlay(
                object_id=obj.object_id,
                measured_at_utc=latest_ground[obj.object_id].observed_at_utc,
                truth_at_utc=clock.scenario_time_utc,
                measurement_position_km=latest_ground[obj.object_id].measured_state.position_km,
                truth_position_km=self._engine._truth_state(
                    obj.object_id, clock.elapsed_sim_seconds
                ).position_km,
            )
            for obj in self._engine.scenario.objects
            if obj.object_id in latest_ground
        )
        return EvaluationSnapshot(
            metrics=EvaluationMetrics(
                sample_count=count,
                raw_position_rmse_km=sqrt(raw_squared / count) if count else None,
                filtered_position_rmse_km=sqrt(filtered_squared / count) if count else None,
            ),
            overlays=overlays,
            conjunctions=self._conjunction_evaluation(
                conjunctions, conjunction_config or ConjunctionConfig(), clock
            ),
            sizes=self._size_evaluation(size_estimates),
        )

    def _size_evaluation(self, estimates: tuple[SizeEstimate, ...]) -> SizeEvaluation:
        entries = []
        for estimate in estimates:
            if estimate.evidence_count == 0:
                continue
            true_diameter, true_reflectivity = self._engine._truth_photometry[estimate.object_id]
            entries.append(SizeEvaluationEntry(
                object_id=estimate.object_id,
                true_diameter_m=true_diameter,
                true_reflectivity=true_reflectivity,
                covered=estimate.diameter_min_m <= true_diameter <= estimate.diameter_max_m,
                interval_width_m=estimate.interval_width_m,
                evidence_count=estimate.evidence_count,
            ))
        return SizeEvaluation(
            entries=tuple(entries),
            coverage_fraction=(sum(entry.covered for entry in entries) / len(entries)) if entries else None,
            mean_interval_width_m=(sum(entry.interval_width_m for entry in entries) / len(entries)) if entries else None,
        )

    def _conjunction_evaluation(
        self,
        conjunctions: tuple[ConjunctionSummary, ...],
        config: ConjunctionConfig,
        clock: SimulationClock,
    ) -> ConjunctionEvaluationList:
        results: list[ConjunctionEvaluation] = []
        for event in conjunctions:
            def truth_distance(offset: float) -> float:
                at = clock.elapsed_sim_seconds + offset
                protected = np.asarray(self._engine._truth_state(event.protected_id, at).position_km)
                debris = np.asarray(self._engine._truth_state(event.debris_id, at).position_km)
                return float(np.linalg.norm(debris - protected))

            offsets = np.linspace(
                0.0, config.horizon_sim_s,
                max(3, int(config.horizon_sim_s / 10) + 1),
            )
            distances = np.asarray([truth_distance(float(offset)) for offset in offsets])
            best = int(np.argmin(distances))
            boundary = best == 0 or best == len(offsets) - 1
            if boundary:
                minimum_offset = float(offsets[best])
            else:
                left, right = float(offsets[best - 1]), float(offsets[best + 1])
                golden = (sqrt(5) - 1) / 2
                c = right - golden * (right - left)
                d = left + golden * (right - left)
                for _ in range(36):
                    if truth_distance(c) < truth_distance(d):
                        right, d = d, c
                        c = right - golden * (right - left)
                    else:
                        left, c = c, d
                        d = left + golden * (right - left)
                minimum_offset = (left + right) / 2
            truth_at = clock.scenario_time_utc + timedelta(seconds=minimum_offset)
            truth_miss = truth_distance(minimum_offset)
            results.append(ConjunctionEvaluation(
                event_id=event.event_id,
                predicted_tca_utc=event.tca_utc,
                truth_minimum_at_utc=truth_at,
                truth_minimum_at_horizon_boundary=boundary,
                tca_error_sim_s=None if boundary else abs((event.tca_utc - truth_at).total_seconds()),
                predicted_miss_distance_km=event.miss_distance_km,
                truth_minimum_distance_km=truth_miss,
                miss_distance_error_km=None if boundary else abs(event.miss_distance_km - truth_miss),
                predicted_detection_lead_time_sim_s=event.first_detection_lead_time_sim_s,
                truth_detection_lead_time_sim_s=None if boundary else max(
                    0.0, (truth_at - event.first_detected_at_utc).total_seconds()
                ),
            ))
        return ConjunctionEvaluationList(events=tuple(results))
