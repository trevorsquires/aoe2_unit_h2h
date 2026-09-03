"""Opening movement timing for deterministic composition battles."""

from __future__ import annotations

from dataclasses import dataclass
from math import inf, isfinite
from typing import Literal

from composition_matchups import ResolvedUnitGroup, TargetAssignment
from group_combat import EngagementParameters


Side = Literal["side_a", "side_b"]
GroupKey = tuple[Side, str]


@dataclass(frozen=True)
class OpeningMovementResult:
    start_times: dict[GroupKey, float]
    starting_separation: float


def _key(side: Side, group: ResolvedUnitGroup) -> GroupKey:
    return side, group.unit_profile_id


def _target_keys(
    assignments: tuple[TargetAssignment, ...],
    side: Side,
    target_side: Side,
) -> dict[GroupKey, GroupKey]:
    return {
        (side, assignment.attacker.unit_profile_id): (
            target_side,
            assignment.target.unit_profile_id,
        )
        for assignment in assignments
    }


def _direction(from_position: float, to_position: float, epsilon: float) -> float:
    if abs(to_position - from_position) <= epsilon:
        return 0.0
    return 1.0 if to_position > from_position else -1.0


def calculate_opening_attack_times(
    side_a: tuple[ResolvedUnitGroup, ...],
    side_b: tuple[ResolvedUnitGroup, ...],
    assignments_from_a: tuple[TargetAssignment, ...],
    assignments_from_b: tuple[TargetAssignment, ...],
    parameters: EngagementParameters = EngagementParameters(),
    *,
    epsilon: float = 1e-9,
) -> OpeningMovementResult:
    """Precompute initial attack timings from simple 1D movement."""

    if parameters.starting_separation < 0:
        raise ValueError("starting_separation cannot be negative")
    if parameters.closing_speed_multiplier <= 0:
        raise ValueError("closing_speed_multiplier must be greater than zero")
    if epsilon < 0:
        raise ValueError("epsilon cannot be negative")

    groups: dict[GroupKey, ResolvedUnitGroup] = {
        **{_key("side_a", group): group for group in side_a},
        **{_key("side_b", group): group for group in side_b},
    }
    targets = {
        **_target_keys(assignments_from_a, "side_a", "side_b"),
        **_target_keys(assignments_from_b, "side_b", "side_a"),
    }
    missing_targets = set(groups) - set(targets)
    if missing_targets:
        raise ValueError(f"Missing opening targets for: {sorted(missing_targets)}")

    half_separation = parameters.starting_separation / 2
    positions: dict[GroupKey, float] = {
        **{_key("side_a", group): -half_separation for group in side_a},
        **{_key("side_b", group): half_separation for group in side_b},
    }
    start_times: dict[GroupKey, float] = {}
    elapsed = 0.0

    def in_range(group_key: GroupKey) -> bool:
        target_key = targets[group_key]
        distance = abs(positions[target_key] - positions[group_key])
        return distance <= groups[group_key].unit.range + epsilon

    def mark_in_range() -> bool:
        changed = False
        for group_key in groups:
            if group_key not in start_times and in_range(group_key):
                start_times[group_key] = elapsed
                changed = True
        return changed

    def velocity(group_key: GroupKey) -> float:
        if group_key in start_times:
            return 0.0
        target_key = targets[group_key]
        direction = _direction(positions[group_key], positions[target_key], epsilon)
        return direction * groups[group_key].unit.speed * parameters.closing_speed_multiplier

    mark_in_range()
    while len(start_times) < len(groups):
        velocities = {group_key: velocity(group_key) for group_key in groups}
        candidates: list[float] = []
        for group_key in groups:
            if group_key in start_times:
                continue
            target_key = targets[group_key]
            distance = abs(positions[target_key] - positions[group_key])
            distance_to_cover = distance - groups[group_key].unit.range
            if distance_to_cover <= epsilon:
                candidates.append(0.0)
                continue
            direction = _direction(positions[group_key], positions[target_key], epsilon)
            distance_rate = direction * (velocities[target_key] - velocities[group_key])
            closing_speed = -distance_rate
            if closing_speed > epsilon:
                candidates.append(distance_to_cover / closing_speed)

        finite_candidates = [candidate for candidate in candidates if isfinite(candidate)]
        if not finite_candidates:
            for group_key in groups:
                if group_key not in start_times:
                    start_times[group_key] = inf
            break

        elapsed += min(finite_candidates)
        for group_key, value in velocities.items():
            if group_key not in start_times:
                positions[group_key] += value * min(finite_candidates)
        mark_in_range()

    return OpeningMovementResult(
        start_times=start_times,
        starting_separation=parameters.starting_separation,
    )
