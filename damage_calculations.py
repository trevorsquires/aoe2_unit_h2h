"""Pure data loading and combat calculations for the AoE2 matchup app."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from math import floor
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping, Sequence

import yaml


DEFAULT_DATA_PATH = Path(__file__).parent / "data" / "aoe2_de_2026-06-30.yaml"
MISSING_ARMOR = 1000


class DataValidationError(ValueError):
    """Raised when the static combat dataset is internally inconsistent."""


@dataclass(frozen=True)
class ResourceCost:
    food: float = 0
    wood: float = 0
    gold: float = 0
    stone: float = 0

    @property
    def total(self) -> float:
        return self.food + self.wood + self.gold + self.stone

    def scale(self, factor: float) -> "ResourceCost":
        return ResourceCost(
            food=self.food * factor,
            wood=self.wood * factor,
            gold=self.gold * factor,
            stone=self.stone * factor,
        )


@dataclass(frozen=True)
class UnitStats:
    hp: float
    attacks: Mapping[str, float]
    armors: Mapping[str, float]
    costs: ResourceCost


@dataclass(frozen=True)
class UnitTier:
    id: str
    name: str
    age: str
    stats: UnitStats


@dataclass(frozen=True)
class UnitLine:
    id: str
    name: str
    building: str
    tiers: tuple[UnitTier, ...]
    source: str


@dataclass(frozen=True)
class Upgrade:
    id: str
    name: str
    age: str
    applies_to: frozenset[str]
    hp: float
    attacks: Mapping[str, float]
    armors: Mapping[str, float]
    source: str


@dataclass(frozen=True)
class CombatDataset:
    schema_version: int
    game: str
    snapshot_date: str
    notes: str
    lines: Mapping[str, UnitLine]
    upgrades: Mapping[str, Upgrade]

    def upgrades_for(self, line_id: str) -> tuple[Upgrade, ...]:
        if line_id not in self.lines:
            raise KeyError(f"Unknown unit line: {line_id}")
        return tuple(upgrade for upgrade in self.upgrades.values() if line_id in upgrade.applies_to)


@dataclass(frozen=True)
class ResolvedUnit:
    line_id: str
    tier_id: str
    line_name: str
    name: str
    building: str
    age: str
    hp: float
    attacks: Mapping[str, float]
    armors: Mapping[str, float]
    costs: ResourceCost
    upgrade_ids: tuple[str, ...]
    upgrade_names: tuple[str, ...]

    @property
    def melee_armor(self) -> float:
        return self.armors["melee"]

    @property
    def pierce_armor(self) -> float:
        return self.armors["pierce"]

    @property
    def main_attack_type(self) -> str:
        basic = {key: self.attacks.get(key, 0) for key in ("melee", "pierce")}
        return max(basic, key=basic.get)

    @property
    def main_attack(self) -> float:
        return self.attacks[self.main_attack_type]


@dataclass(frozen=True)
class DamageResult:
    attacker: ResolvedUnit
    defender: ResolvedUnit
    damage: float
    hits_to_kill: int
    contributions: Mapping[str, float]
    hp_fraction_removed: float
    resource_loss: ResourceCost

    @property
    def resource_loss_total(self) -> float:
        return self.resource_loss.total


def _mapping(values: Mapping[str, Any], context: str) -> Mapping[str, float]:
    if not isinstance(values, Mapping):
        raise DataValidationError(f"{context} must be a mapping")
    result: dict[str, float] = {}
    for key, value in values.items():
        if not isinstance(key, str) or not key:
            raise DataValidationError(f"{context} contains an invalid armor-class name")
        if not isinstance(value, (int, float)):
            raise DataValidationError(f"{context}.{key} must be numeric")
        result[key] = float(value)
    return MappingProxyType(result)


def _parse_costs(raw: Any, context: str) -> ResourceCost:
    if not isinstance(raw, Mapping):
        raise DataValidationError(f"{context} must be a mapping")
    allowed = {"food", "wood", "gold", "stone"}
    unknown = set(raw) - allowed
    if unknown:
        raise DataValidationError(f"{context} contains unknown resources: {sorted(unknown)}")
    values: dict[str, float] = {}
    for resource in allowed:
        value = raw.get(resource, 0)
        if not isinstance(value, (int, float)) or value < 0:
            raise DataValidationError(f"{context}.{resource} must be a non-negative number")
        values[resource] = float(value)
    cost = ResourceCost(**values)
    if cost.total <= 0:
        raise DataValidationError(f"{context} must define at least one positive resource cost")
    return cost


def _required_text(raw: Mapping[str, Any], key: str, context: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip():
        raise DataValidationError(f"{context}.{key} must be non-empty text")
    return value.strip()


def _validate_source(source: str, context: str) -> None:
    if not source.startswith("https://ageofempires.fandom.com/wiki/"):
        raise DataValidationError(f"{context}.source must be an Age of Empires Wiki URL")


def _parse_stats(raw: Any, context: str) -> UnitStats:
    if not isinstance(raw, Mapping):
        raise DataValidationError(f"{context} must be a mapping")
    hp = raw.get("hp")
    if not isinstance(hp, (int, float)) or hp <= 0:
        raise DataValidationError(f"{context}.hp must be greater than zero")
    attacks = _mapping(raw.get("attacks", {}), f"{context}.attacks")
    armors = _mapping(raw.get("armors", {}), f"{context}.armors")
    if not ({"melee", "pierce"} & attacks.keys()):
        raise DataValidationError(f"{context}.attacks must define melee or pierce")
    if not ({"melee", "pierce"} <= armors.keys()):
        raise DataValidationError(f"{context}.armors must define melee and pierce")
    costs = _parse_costs(raw.get("costs"), f"{context}.costs")
    return UnitStats(float(hp), attacks, armors, costs)


def load_dataset(path: str | Path = DEFAULT_DATA_PATH) -> CombatDataset:
    """Load and fully validate a versioned YAML combat dataset."""

    data_path = Path(path)
    try:
        raw = yaml.safe_load(data_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise DataValidationError(f"Could not load {data_path}: {exc}") from exc
    if not isinstance(raw, Mapping):
        raise DataValidationError("Dataset root must be a mapping")
    if raw.get("schema_version") != 1:
        raise DataValidationError("Only schema_version 1 is supported")

    metadata = raw.get("metadata")
    if not isinstance(metadata, Mapping):
        raise DataValidationError("metadata must be a mapping")
    game = _required_text(metadata, "game", "metadata")
    snapshot_date = _required_text(metadata, "snapshot_date", "metadata")
    notes = _required_text(metadata, "notes", "metadata")

    raw_lines = raw.get("unit_lines")
    if not isinstance(raw_lines, Sequence) or isinstance(raw_lines, (str, bytes)):
        raise DataValidationError("unit_lines must be a list")
    lines: dict[str, UnitLine] = {}
    for index, item in enumerate(raw_lines):
        context = f"unit_lines[{index}]"
        if not isinstance(item, Mapping):
            raise DataValidationError(f"{context} must be a mapping")
        line_id = _required_text(item, "id", context)
        if line_id in lines:
            raise DataValidationError(f"Duplicate unit-line id: {line_id}")
        name = _required_text(item, "name", context)
        building = _required_text(item, "building", context)
        source = _required_text(item, "source", context)
        _validate_source(source, context)
        raw_tiers = item.get("tiers")
        if not isinstance(raw_tiers, Sequence) or isinstance(raw_tiers, (str, bytes)) or not raw_tiers:
            raise DataValidationError(f"{context}.tiers must be a non-empty list")
        tier_ids: set[str] = set()
        tiers: list[UnitTier] = []
        for tier_index, tier_raw in enumerate(raw_tiers):
            tier_context = f"{context}.tiers[{tier_index}]"
            if not isinstance(tier_raw, Mapping):
                raise DataValidationError(f"{tier_context} must be a mapping")
            tier_id = _required_text(tier_raw, "id", tier_context)
            if tier_id in tier_ids:
                raise DataValidationError(f"Duplicate tier id {tier_id} in {line_id}")
            tier_ids.add(tier_id)
            tiers.append(
                UnitTier(
                    id=tier_id,
                    name=_required_text(tier_raw, "name", tier_context),
                    age=_required_text(tier_raw, "age", tier_context),
                    stats=_parse_stats(tier_raw.get("stats"), f"{tier_context}.stats"),
                )
            )
        lines[line_id] = UnitLine(line_id, name, building, tuple(tiers), source)

    raw_upgrades = raw.get("upgrades")
    if not isinstance(raw_upgrades, Sequence) or isinstance(raw_upgrades, (str, bytes)):
        raise DataValidationError("upgrades must be a list")
    upgrades: dict[str, Upgrade] = {}
    for index, item in enumerate(raw_upgrades):
        context = f"upgrades[{index}]"
        if not isinstance(item, Mapping):
            raise DataValidationError(f"{context} must be a mapping")
        upgrade_id = _required_text(item, "id", context)
        if upgrade_id in upgrades:
            raise DataValidationError(f"Duplicate upgrade id: {upgrade_id}")
        applies = item.get("applies_to")
        if not isinstance(applies, Sequence) or isinstance(applies, (str, bytes)) or not applies:
            raise DataValidationError(f"{context}.applies_to must be a non-empty list")
        unknown_lines = set(applies) - lines.keys()
        if unknown_lines:
            raise DataValidationError(f"{context} references unknown lines: {sorted(unknown_lines)}")
        modifiers = item.get("modifiers")
        if not isinstance(modifiers, Mapping) or not modifiers:
            raise DataValidationError(f"{context}.modifiers must be a non-empty mapping")
        hp = modifiers.get("hp", 0)
        if not isinstance(hp, (int, float)):
            raise DataValidationError(f"{context}.modifiers.hp must be numeric")
        attacks = _mapping(modifiers.get("attacks", {}), f"{context}.modifiers.attacks")
        armors = _mapping(modifiers.get("armors", {}), f"{context}.modifiers.armors")
        if not hp and not attacks and not armors:
            raise DataValidationError(f"{context} has no effective modifier")
        source = _required_text(item, "source", context)
        _validate_source(source, context)
        upgrades[upgrade_id] = Upgrade(
            id=upgrade_id,
            name=_required_text(item, "name", context),
            age=_required_text(item, "age", context),
            applies_to=frozenset(applies),
            hp=float(hp),
            attacks=attacks,
            armors=armors,
            source=source,
        )

    return CombatDataset(
        schema_version=1,
        game=game,
        snapshot_date=snapshot_date,
        notes=notes,
        lines=MappingProxyType(lines),
        upgrades=MappingProxyType(upgrades),
    )


@lru_cache(maxsize=1)
def get_dataset() -> CombatDataset:
    return load_dataset(DEFAULT_DATA_PATH)


def resolve_unit(
    line_id: str,
    tier_id: str,
    upgrade_ids: Sequence[str] = (),
    *,
    dataset: CombatDataset | None = None,
) -> ResolvedUnit:
    """Resolve a configured tier and independent research choices into final stats."""

    data = dataset or get_dataset()
    try:
        line = data.lines[line_id]
    except KeyError as exc:
        raise ValueError(f"Unknown unit line: {line_id}") from exc
    tier = next((candidate for candidate in line.tiers if candidate.id == tier_id), None)
    if tier is None:
        raise ValueError(f"Unknown tier {tier_id!r} for unit line {line_id!r}")
    if len(set(upgrade_ids)) != len(upgrade_ids):
        raise ValueError("upgrade_ids cannot contain duplicates")

    hp = tier.stats.hp
    attacks = dict(tier.stats.attacks)
    armors = dict(tier.stats.armors)
    selected: list[Upgrade] = []
    for upgrade_id in upgrade_ids:
        try:
            upgrade = data.upgrades[upgrade_id]
        except KeyError as exc:
            raise ValueError(f"Unknown upgrade: {upgrade_id}") from exc
        if line_id not in upgrade.applies_to:
            raise ValueError(f"{upgrade.name} does not apply to {line.name}")
        selected.append(upgrade)
        hp += upgrade.hp
        for armor_class, amount in upgrade.attacks.items():
            attacks[armor_class] = attacks.get(armor_class, 0) + amount
        for armor_class, amount in upgrade.armors.items():
            armors[armor_class] = armors.get(armor_class, MISSING_ARMOR) + amount

    return ResolvedUnit(
        line_id=line_id,
        tier_id=tier_id,
        line_name=line.name,
        name=tier.name,
        building=line.building,
        age=tier.age,
        hp=hp,
        attacks=MappingProxyType(attacks),
        armors=MappingProxyType(armors),
        costs=tier.stats.costs,
        upgrade_ids=tuple(upgrade.id for upgrade in selected),
        upgrade_names=tuple(upgrade.name for upgrade in selected),
    )


def calculate_damage(attacker: ResolvedUnit, defender: ResolvedUnit) -> DamageResult:
    """Calculate one successful primary hit, without terrain, splash, or accuracy."""

    contributions: dict[str, float] = {}
    for armor_class, attack in attacker.attacks.items():
        armor = defender.armors.get(armor_class, MISSING_ARMOR)
        contribution = max(min(0.0, attack), attack - armor)
        if contribution:
            contributions[armor_class] = contribution
    damage = max(1.0, sum(contributions.values()))
    hits = floor((defender.hp - 1) / damage) + 1
    hp_fraction_removed = min(damage / defender.hp, 1.0)
    return DamageResult(
        attacker=attacker,
        defender=defender,
        damage=damage,
        hits_to_kill=hits,
        contributions=MappingProxyType(contributions),
        hp_fraction_removed=hp_fraction_removed,
        resource_loss=defender.costs.scale(hp_fraction_removed),
    )
