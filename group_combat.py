"""Phase 1 group-vs-group damage calculations for resolved composition units."""

from __future__ import annotations

from dataclasses import dataclass
from math import inf

from composition_data import ResolvedCompositionUnit
from damage_calculations import ResourceCost, calculate_damage


@dataclass(frozen=True)
class EngagementParameters:
    closing_speed_multiplier: float = 1.0
    starting_separation: float = 40.0


@dataclass(frozen=True)
class UnitGroupDamageResult:
    attacker: ResolvedCompositionUnit
    defender: ResolvedCompositionUnit
    attacker_count: float
    defender_count: float
    damage_per_hit: float
    hits_per_second: float
    raw_damage_per_second: float
    engagement_modifier: float
    time_until_contributing: float
    effective_damage_per_second: float
    raw_resource_damage_per_second: ResourceCost
    effective_resource_damage_per_second: ResourceCost
    defender_total_hp: float
    time_to_eliminate: float


def opening_engagement_delay(
    attacker: ResolvedCompositionUnit,
    defender: ResolvedCompositionUnit | None = None,
    parameters: EngagementParameters = EngagementParameters(),
    *,
    opening_distance: float | None = None,
) -> float:
    """Estimate the opening delay before an attacker starts contributing damage."""

    if parameters.closing_speed_multiplier <= 0:
        raise ValueError("closing_speed_multiplier must be greater than zero")
    if opening_distance is None:
        if defender is None:
            raise ValueError("defender is required when opening_distance is not provided")
        initial_distance = max(attacker.range, defender.range)
    else:
        if opening_distance < 0:
            raise ValueError("opening_distance cannot be negative")
        initial_distance = opening_distance
    distance_to_cover = max(0.0, initial_distance - attacker.range)
    if distance_to_cover == 0:
        return 0.0
    return distance_to_cover / (attacker.speed * parameters.closing_speed_multiplier)


def range_speed_engagement_modifier(
    attacker: ResolvedCompositionUnit,
    defender: ResolvedCompositionUnit,
    parameters: EngagementParameters = EngagementParameters(),
) -> float:
    """Compatibility shim for older callers; range/speed now affects opening delay."""

    opening_engagement_delay(attacker, defender, parameters)
    return 1.0


def calculate_unit_group_damage(
    attacker: ResolvedCompositionUnit,
    attacker_count: float,
    defender: ResolvedCompositionUnit,
    defender_count: float,
    parameters: EngagementParameters = EngagementParameters(),
) -> UnitGroupDamageResult:
    """Calculate DPS and survival time for one static unit group attacking another."""

    if attacker_count < 0:
        raise ValueError("attacker_count cannot be negative")
    if defender_count < 0:
        raise ValueError("defender_count cannot be negative")
    defender_total_hp = defender.hp * defender_count
    hit = calculate_damage(attacker.combat, defender.combat)
    hits_per_second = 0.0
    if attacker.reload_time > 0:
        hits_per_second = attacker_count * attacker.accuracy / attacker.reload_time
    raw_dps = hit.damage * hits_per_second
    raw_resource_dps = hit.resource_loss.scale(hits_per_second)
    delay = opening_engagement_delay(attacker, defender, parameters)
    modifier = 1.0
    effective_dps = raw_dps * modifier
    effective_resource_dps = raw_resource_dps.scale(modifier)
    if defender_count == 0:
        time_to_eliminate = 0.0
    elif effective_dps == 0:
        time_to_eliminate = inf
    else:
        time_to_eliminate = defender_total_hp / effective_dps
    return UnitGroupDamageResult(
        attacker=attacker,
        defender=defender,
        attacker_count=attacker_count,
        defender_count=defender_count,
        damage_per_hit=hit.damage,
        hits_per_second=hits_per_second,
        raw_damage_per_second=raw_dps,
        engagement_modifier=modifier,
        time_until_contributing=delay,
        effective_damage_per_second=effective_dps,
        raw_resource_damage_per_second=raw_resource_dps,
        effective_resource_damage_per_second=effective_resource_dps,
        defender_total_hp=defender_total_hp,
        time_to_eliminate=time_to_eliminate,
    )
