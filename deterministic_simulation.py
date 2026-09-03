"""Phase 3 event-based deterministic composition battles."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from math import isfinite
from types import MappingProxyType
from typing import Literal, Mapping

from composition_data import CompositionDataset
from composition_matchups import (
    ResolvedUnitGroup,
    TargetAssignment,
    choose_best_target,
    resolve_composition,
)
from damage_calculations import CombatDataset
from group_combat import EngagementParameters, calculate_unit_group_damage
from opening_movement import calculate_opening_attack_times


Side = Literal["side_a", "side_b"]
Outcome = Literal["side_a", "side_b", "draw", "stalemate", "max_periods"]


@dataclass(frozen=True)
class CombatPeriod:
    index: int
    start_time: float
    duration: float
    side_a_start_counts: Mapping[str, float]
    side_b_start_counts: Mapping[str, float]
    side_a_end_counts: Mapping[str, float]
    side_b_end_counts: Mapping[str, float]
    assignments_from_a: tuple[TargetAssignment, ...]
    assignments_from_b: tuple[TargetAssignment, ...]
    started_groups: tuple[str, ...]
    eliminated_groups: tuple[str, ...]

    @property
    def end_time(self) -> float:
        return self.start_time + self.duration


@dataclass(frozen=True)
class DeterministicBattleResult:
    side_a_civilization_id: str
    side_b_civilization_id: str
    periods: tuple[CombatPeriod, ...]
    side_a_remaining: tuple[ResolvedUnitGroup, ...]
    side_b_remaining: tuple[ResolvedUnitGroup, ...]
    elapsed_time: float
    outcome: Outcome

    @property
    def winner(self) -> Side | None:
        if self.outcome in ("side_a", "side_b"):
            return self.outcome
        return None


def _count_map(groups: tuple[ResolvedUnitGroup, ...]) -> Mapping[str, float]:
    return MappingProxyType({group.unit_profile_id: group.count for group in groups})


def _active_groups(
    groups_by_id: Mapping[str, ResolvedUnitGroup],
    remaining_hp: Mapping[str, float],
    *,
    epsilon: float,
) -> tuple[ResolvedUnitGroup, ...]:
    active: list[ResolvedUnitGroup] = []
    for unit_profile_id, group in groups_by_id.items():
        hp = remaining_hp[unit_profile_id]
        if hp <= epsilon:
            continue
        active.append(
            ResolvedUnitGroup(
                civilization_id=group.civilization_id,
                unit_profile_id=group.unit_profile_id,
                count=hp / group.unit.hp,
                unit=group.unit,
            )
        )
    return tuple(active)


def _active_outcome(
    side_a: tuple[ResolvedUnitGroup, ...],
    side_b: tuple[ResolvedUnitGroup, ...],
) -> Outcome | None:
    if side_a and side_b:
        return None
    if side_a:
        return "side_a"
    if side_b:
        return "side_b"
    return "draw"


def _assign_targets_with_overrides(
    attackers: tuple[ResolvedUnitGroup, ...],
    defenders: tuple[ResolvedUnitGroup, ...],
    parameters: EngagementParameters,
    overrides: Mapping[str, str],
) -> tuple[TargetAssignment, ...]:
    defender_by_id = {defender.unit_profile_id: defender for defender in defenders}
    assignments: list[TargetAssignment] = []
    for attacker in attackers:
        target_id = overrides.get(attacker.unit_profile_id)
        if target_id in defender_by_id:
            target = defender_by_id[target_id]
            assignments.append(
                TargetAssignment(
                    attacker=attacker,
                    target=target,
                    result=calculate_unit_group_damage(
                        attacker.unit,
                        attacker.count,
                        target.unit,
                        target.count,
                        parameters,
                    ),
                )
            )
        else:
            assignments.append(choose_best_target(attacker, defenders, parameters))
    return tuple(assignments)


def _eligible_groups(
    side: Side,
    groups: tuple[ResolvedUnitGroup, ...],
    start_times: Mapping[tuple[Side, str], float],
    elapsed: float,
    epsilon: float,
) -> tuple[ResolvedUnitGroup, ...]:
    return tuple(
        group
        for group in groups
        if start_times[(side, group.unit_profile_id)] <= elapsed + epsilon
    )


def _started_now(
    side: Side,
    groups: tuple[ResolvedUnitGroup, ...],
    start_times: Mapping[tuple[Side, str], float],
    elapsed: float,
    reported: set[tuple[Side, str]],
    epsilon: float,
) -> tuple[str, ...]:
    started: list[str] = []
    for group in groups:
        key = (side, group.unit_profile_id)
        if key not in reported and start_times[key] <= elapsed + epsilon:
            reported.add(key)
            started.append(f"{side}:{group.unit_profile_id}")
    return tuple(started)


def simulate_composition_battle(
    side_a_civilization_id: str,
    side_a_unit_counts: Mapping[str, float],
    side_b_civilization_id: str,
    side_b_unit_counts: Mapping[str, float],
    parameters: EngagementParameters = EngagementParameters(),
    *,
    composition_data: CompositionDataset | None = None,
    combat_data: CombatDataset | None = None,
    target_overrides: Mapping[Side, Mapping[str, str]] | None = None,
    max_periods: int = 100,
    epsilon: float = 1e-9,
) -> DeterministicBattleResult:
    """Run an event-based deterministic battle until one side is eliminated."""

    if max_periods <= 0:
        raise ValueError("max_periods must be greater than zero")
    if epsilon < 0:
        raise ValueError("epsilon cannot be negative")
    overrides = target_overrides or {}
    side_a_overrides = overrides.get("side_a", {})
    side_b_overrides = overrides.get("side_b", {})

    initial_a = resolve_composition(
        side_a_civilization_id,
        side_a_unit_counts,
        composition_data=composition_data,
        combat_data=combat_data,
    )
    initial_b = resolve_composition(
        side_b_civilization_id,
        side_b_unit_counts,
        composition_data=composition_data,
        combat_data=combat_data,
    )
    groups_a = {group.unit_profile_id: group for group in initial_a}
    groups_b = {group.unit_profile_id: group for group in initial_b}
    hp_a = {group.unit_profile_id: group.count * group.unit.hp for group in initial_a}
    hp_b = {group.unit_profile_id: group.count * group.unit.hp for group in initial_b}
    initial_assignments_a = _assign_targets_with_overrides(
        initial_a,
        initial_b,
        parameters,
        side_a_overrides,
    )
    initial_assignments_b = _assign_targets_with_overrides(
        initial_b,
        initial_a,
        parameters,
        side_b_overrides,
    )
    opening = calculate_opening_attack_times(
        initial_a,
        initial_b,
        initial_assignments_a,
        initial_assignments_b,
        parameters,
        epsilon=epsilon,
    )
    start_times = opening.start_times
    reported_started: set[tuple[Side, str]] = set()

    periods: list[CombatPeriod] = []
    elapsed = 0.0
    outcome: Outcome = "max_periods"

    for period_index in range(max_periods):
        active_a = _active_groups(groups_a, hp_a, epsilon=epsilon)
        active_b = _active_groups(groups_b, hp_b, epsilon=epsilon)
        finished = _active_outcome(active_a, active_b)
        if finished is not None:
            outcome = finished
            break

        eligible_a = _eligible_groups("side_a", active_a, start_times, elapsed, epsilon)
        eligible_b = _eligible_groups("side_b", active_b, start_times, elapsed, epsilon)
        assignments_a = _assign_targets_with_overrides(
            eligible_a,
            active_b,
            parameters,
            side_a_overrides,
        )
        assignments_b = _assign_targets_with_overrides(
            eligible_b,
            active_a,
            parameters,
            side_b_overrides,
        )
        incoming: dict[tuple[Side, str], float] = defaultdict(float)
        for assignment in assignments_a:
            incoming[("side_b", assignment.target.unit_profile_id)] += (
                assignment.result.effective_damage_per_second
            )
        for assignment in assignments_b:
            incoming[("side_a", assignment.target.unit_profile_id)] += (
                assignment.result.effective_damage_per_second
            )

        times_to_elimination: list[float] = []
        for (side, unit_profile_id), damage_per_second in incoming.items():
            if damage_per_second <= epsilon:
                continue
            remaining = hp_a[unit_profile_id] if side == "side_a" else hp_b[unit_profile_id]
            if remaining > epsilon:
                times_to_elimination.append(remaining / damage_per_second)
        next_start_times = [
            start_time
            for side, unit_profile_id in start_times
            for start_time in [start_times[(side, unit_profile_id)]]
            if isfinite(start_time)
            and start_time > elapsed + epsilon
            and (
                hp_a[unit_profile_id] if side == "side_a" else hp_b[unit_profile_id]
            )
            > epsilon
        ]
        event_durations = list(times_to_elimination)
        if next_start_times:
            event_durations.append(min(next_start_times) - elapsed)
        if not event_durations:
            outcome = "stalemate"
            break

        duration = min(event_durations)
        side_a_start = _count_map(active_a)
        side_b_start = _count_map(active_b)
        start_hp_a = dict(hp_a)
        start_hp_b = dict(hp_b)
        started_groups = _started_now(
            "side_a",
            active_a,
            start_times,
            elapsed,
            reported_started,
            epsilon,
        ) + _started_now(
            "side_b",
            active_b,
            start_times,
            elapsed,
            reported_started,
            epsilon,
        )

        for (side, unit_profile_id), damage_per_second in incoming.items():
            if side == "side_a":
                hp_a[unit_profile_id] = max(0.0, hp_a[unit_profile_id] - damage_per_second * duration)
                if hp_a[unit_profile_id] <= epsilon:
                    hp_a[unit_profile_id] = 0.0
            else:
                hp_b[unit_profile_id] = max(0.0, hp_b[unit_profile_id] - damage_per_second * duration)
                if hp_b[unit_profile_id] <= epsilon:
                    hp_b[unit_profile_id] = 0.0

        elapsed += duration
        active_a_end = _active_groups(groups_a, hp_a, epsilon=epsilon)
        active_b_end = _active_groups(groups_b, hp_b, epsilon=epsilon)
        eliminated = tuple(
            key
            for side, groups, before, after in (
                ("side_a", groups_a, start_hp_a, hp_a),
                ("side_b", groups_b, start_hp_b, hp_b),
            )
            for key in (
                f"{side}:{unit_profile_id}"
                for unit_profile_id in groups
                if before[unit_profile_id] > epsilon and after[unit_profile_id] <= epsilon
            )
        )
        periods.append(
            CombatPeriod(
                index=period_index,
                start_time=elapsed - duration,
                duration=duration,
                side_a_start_counts=side_a_start,
                side_b_start_counts=side_b_start,
                side_a_end_counts=_count_map(active_a_end),
                side_b_end_counts=_count_map(active_b_end),
                assignments_from_a=assignments_a,
                assignments_from_b=assignments_b,
                started_groups=started_groups,
                eliminated_groups=eliminated,
            )
        )
    final_a = _active_groups(groups_a, hp_a, epsilon=epsilon)
    final_b = _active_groups(groups_b, hp_b, epsilon=epsilon)
    if outcome == "max_periods":
        finished = _active_outcome(final_a, final_b)
        if finished is not None:
            outcome = finished
    return DeterministicBattleResult(
        side_a_civilization_id=side_a_civilization_id,
        side_b_civilization_id=side_b_civilization_id,
        periods=tuple(periods),
        side_a_remaining=final_a,
        side_b_remaining=final_b,
        elapsed_time=elapsed,
        outcome=outcome,
    )
