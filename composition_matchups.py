"""Phase 2 static target assignment for late-game unit compositions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from composition_data import (
    CompositionDataset,
    ResolvedCompositionUnit,
    get_composition_dataset,
    resolve_civilization_unit,
)
from damage_calculations import CombatDataset
from group_combat import EngagementParameters, UnitGroupDamageResult, calculate_unit_group_damage


@dataclass(frozen=True)
class ResolvedUnitGroup:
    civilization_id: str
    unit_profile_id: str
    count: float
    unit: ResolvedCompositionUnit

    @property
    def label(self) -> str:
        return f"{self.civilization_id}.{self.unit_profile_id}"


@dataclass(frozen=True)
class TargetAssignment:
    attacker: ResolvedUnitGroup
    target: ResolvedUnitGroup
    result: UnitGroupDamageResult

    @property
    def score(self) -> float:
        return self.result.effective_resource_damage_per_second.total


@dataclass(frozen=True)
class StaticCompositionMatchup:
    side_a: tuple[ResolvedUnitGroup, ...]
    side_b: tuple[ResolvedUnitGroup, ...]
    assignments_from_a: tuple[TargetAssignment, ...]
    assignments_from_b: tuple[TargetAssignment, ...]

    @property
    def assignments(self) -> tuple[TargetAssignment, ...]:
        return self.assignments_from_a + self.assignments_from_b


def resolve_composition(
    civilization_id: str,
    unit_counts: Mapping[str, float],
    *,
    composition_data: CompositionDataset | None = None,
    combat_data: CombatDataset | None = None,
) -> tuple[ResolvedUnitGroup, ...]:
    """Resolve a civ composition from unit-profile counts."""

    if not unit_counts:
        raise ValueError("unit_counts cannot be empty")
    composition_dataset = composition_data or get_composition_dataset()
    groups: list[ResolvedUnitGroup] = []
    for unit_profile_id, count in unit_counts.items():
        if not isinstance(count, (int, float)) or count <= 0:
            raise ValueError(f"count for {unit_profile_id} must be greater than zero")
        unit = resolve_civilization_unit(
            civilization_id,
            unit_profile_id,
            composition_data=composition_dataset,
            combat_data=combat_data,
        )
        groups.append(
            ResolvedUnitGroup(
                civilization_id=civilization_id,
                unit_profile_id=unit_profile_id,
                count=float(count),
                unit=unit,
            )
        )
    return tuple(groups)


def choose_best_target(
    attacker: ResolvedUnitGroup,
    defenders: tuple[ResolvedUnitGroup, ...],
    parameters: EngagementParameters = EngagementParameters(),
) -> TargetAssignment:
    """Choose the defender that maximizes effective resource damage per second."""

    if not defenders:
        raise ValueError("defenders cannot be empty")
    results = [
        calculate_unit_group_damage(
            attacker.unit,
            attacker.count,
            defender.unit,
            defender.count,
            parameters,
        )
        for defender in defenders
    ]
    best_result = max(
        results,
        key=lambda result: (
            result.effective_resource_damage_per_second.total,
            -result.time_to_eliminate,
            result.defender.profile_id,
        ),
    )
    target = next(defender for defender in defenders if defender.unit is best_result.defender)
    return TargetAssignment(attacker=attacker, target=target, result=best_result)


def assign_targets(
    attackers: tuple[ResolvedUnitGroup, ...],
    defenders: tuple[ResolvedUnitGroup, ...],
    parameters: EngagementParameters = EngagementParameters(),
) -> tuple[TargetAssignment, ...]:
    """Assign every attacker group to its best current defender group."""

    if not attackers:
        raise ValueError("attackers cannot be empty")
    if not defenders:
        raise ValueError("defenders cannot be empty")
    return tuple(choose_best_target(attacker, defenders, parameters) for attacker in attackers)


def assign_composition_targets(
    side_a_civilization_id: str,
    side_a_unit_counts: Mapping[str, float],
    side_b_civilization_id: str,
    side_b_unit_counts: Mapping[str, float],
    parameters: EngagementParameters = EngagementParameters(),
    *,
    composition_data: CompositionDataset | None = None,
    combat_data: CombatDataset | None = None,
) -> StaticCompositionMatchup:
    """Resolve two civ compositions and assign each unit group's best offensive target."""

    composition_dataset = composition_data or get_composition_dataset()
    side_a = resolve_composition(
        side_a_civilization_id,
        side_a_unit_counts,
        composition_data=composition_dataset,
        combat_data=combat_data,
    )
    side_b = resolve_composition(
        side_b_civilization_id,
        side_b_unit_counts,
        composition_data=composition_dataset,
        combat_data=combat_data,
    )
    return StaticCompositionMatchup(
        side_a=side_a,
        side_b=side_b,
        assignments_from_a=assign_targets(side_a, side_b, parameters),
        assignments_from_b=assign_targets(side_b, side_a, parameters),
    )
