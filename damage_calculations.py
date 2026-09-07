"""Pure data loading and combat calculations for the AoE2 matchup app."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from math import floor, isfinite
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping, Sequence

import yaml


DEFAULT_DATA_PATH = Path(__file__).parent / "data"
COMBAT_DATA_FILES = {
    "metadata": "metadata.yaml",
    "unit_lines": "unit_lines.yaml",
    "upgrades": "technologies.yaml",
    "civilizations": "civilizations.yaml",
}
AGE_NAMES = ("Dark Age", "Feudal Age", "Castle Age", "Imperial Age")
AGE_RANK = {age: rank for rank, age in enumerate(AGE_NAMES)}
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
class CivilizationBonus:
    id: str
    description: str
    applies_to: frozenset[str]
    applies_to_tiers: frozenset[str]
    hp: float
    hp_multiplier: float
    cost_multipliers: Mapping[str, float]
    attacks: Mapping[str, float]
    armors: Mapping[str, float]
    source: str


@dataclass(frozen=True)
class CombatCivilization:
    id: str
    name: str
    available_tiers: Mapping[str, tuple[str, ...]]
    technology_ids: frozenset[str]
    bonuses: tuple[CivilizationBonus, ...]
    source: str


@dataclass(frozen=True)
class CombatDataset:
    schema_version: int
    game: str
    snapshot_date: str
    notes: str
    lines: Mapping[str, UnitLine]
    upgrades: Mapping[str, Upgrade]
    civilizations: Mapping[str, CombatCivilization]

    def upgrades_for(
        self,
        line_id: str,
        civilization_id: str = "generic",
        age: str | None = None,
    ) -> tuple[Upgrade, ...]:
        if line_id not in self.lines:
            raise KeyError(f"Unknown unit line: {line_id}")
        maximum_age = _age_rank(age) if age is not None else None
        if civilization_id == "generic":
            return tuple(
                upgrade
                for upgrade in self.upgrades.values()
                if line_id in upgrade.applies_to
                and (maximum_age is None or _age_rank(upgrade.age) <= maximum_age)
            )
        civilization = self.civilization(civilization_id)
        return tuple(
            upgrade
            for upgrade in self.upgrades.values()
            if upgrade.id in civilization.technology_ids and line_id in upgrade.applies_to
            and (maximum_age is None or _age_rank(upgrade.age) <= maximum_age)
        )

    @property
    def civilization_ids(self) -> tuple[str, ...]:
        return ("generic", *self.civilizations.keys())

    def civilization_name(self, civilization_id: str) -> str:
        if civilization_id == "generic":
            return "Generic Civ"
        return self.civilization(civilization_id).name

    def civilization(self, civilization_id: str) -> CombatCivilization:
        try:
            return self.civilizations[civilization_id]
        except KeyError as exc:
            raise KeyError(f"Unknown civilization: {civilization_id}") from exc

    def line_ids_for(self, civilization_id: str, age: str | None = None) -> tuple[str, ...]:
        return tuple(
            line_id
            for line_id in self.lines
            if self.tier_ids_for(civilization_id, line_id, age, unavailable_ok=True)
        )

    def tier_ids_for(
        self,
        civilization_id: str,
        line_id: str,
        age: str | None = None,
        *,
        unavailable_ok: bool = False,
    ) -> tuple[str, ...]:
        if line_id not in self.lines:
            raise KeyError(f"Unknown unit line: {line_id}")
        maximum_age = _age_rank(age) if age is not None else None
        if civilization_id == "generic":
            available = {tier.id for tier in self.lines[line_id].tiers}
        else:
            civilization = self.civilization(civilization_id)
            try:
                available = set(civilization.available_tiers[line_id])
            except KeyError as exc:
                if unavailable_ok:
                    return ()
                raise KeyError(f"{civilization.name} cannot field {line_id}") from exc
        return tuple(
            tier.id
            for tier in self.lines[line_id].tiers
            if tier.id in available
            and (maximum_age is None or _age_rank(tier.age) <= maximum_age)
        )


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
    civilization_id: str = "generic"
    civilization_name: str = "Generic Civ"
    bonus_ids: tuple[str, ...] = ()
    bonus_descriptions: tuple[str, ...] = ()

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


def _parse_optional_mapping(raw: Any, context: str) -> Mapping[str, float]:
    if raw is None:
        return MappingProxyType({})
    return _mapping(raw, context)


def _required_text(raw: Mapping[str, Any], key: str, context: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip():
        raise DataValidationError(f"{context}.{key} must be non-empty text")
    return value.strip()


def _age_rank(age: str) -> int:
    try:
        return AGE_RANK[age]
    except KeyError as exc:
        raise ValueError(f"Unknown age: {age}") from exc


def _load_yaml(path: Path) -> Any:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise DataValidationError(f"Could not load {path}: {exc}") from exc


def _load_combat_raw(path: Path) -> Mapping[str, Any]:
    if path.is_file():
        raw = _load_yaml(path)
        if not isinstance(raw, Mapping):
            raise DataValidationError("Dataset root must be a mapping")
        return raw

    raw: dict[str, Any] = {"schema_version": 1}
    for key, filename in COMBAT_DATA_FILES.items():
        component = _load_yaml(path / filename)
        if not isinstance(component, Mapping) or key not in component:
            raise DataValidationError(f"{filename} must contain a {key} mapping or list")
        raw[key] = component[key]
        if "schema_version" in component and component["schema_version"] != 1:
            raise DataValidationError(f"Only schema_version 1 is supported in {filename}")
    return raw


def _validate_source(source: str, context: str) -> None:
    allowed_prefixes = (
        "https://ageofempires.fandom.com/wiki/",
        "https://aoe2techtree.net/",
    )
    if not source.startswith(allowed_prefixes):
        raise DataValidationError(f"{context}.source must be an Age of Empires Wiki or aoe2techtree URL")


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
    """Load and fully validate the thematic YAML combat dataset."""

    data_path = Path(path)
    raw = _load_combat_raw(data_path)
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
            try:
                _age_rank(tiers[-1].age)
            except ValueError as exc:
                raise DataValidationError(f"{tier_context}.age is invalid") from exc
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
        try:
            _age_rank(upgrades[upgrade_id].age)
        except ValueError as exc:
            raise DataValidationError(f"{context}.age is invalid") from exc

    civilizations = _parse_civilizations(raw.get("civilizations", []), lines, upgrades)

    return CombatDataset(
        schema_version=1,
        game=game,
        snapshot_date=snapshot_date,
        notes=notes,
        lines=MappingProxyType(lines),
        upgrades=MappingProxyType(upgrades),
        civilizations=MappingProxyType(civilizations),
    )


def _parse_bonus(raw: Any, context: str, lines: Mapping[str, UnitLine]) -> CivilizationBonus:
    if not isinstance(raw, Mapping):
        raise DataValidationError(f"{context} must be a mapping")
    applies_to = frozenset(_string_list(raw, "applies_to", context, required=False))
    unknown_lines = applies_to - lines.keys()
    if unknown_lines:
        raise DataValidationError(f"{context} references unknown lines: {sorted(unknown_lines)}")
    applies_to_tiers = frozenset(_string_list(raw, "applies_to_tiers", context, required=False))
    known_tiers = {tier.id for line in lines.values() for tier in line.tiers}
    unknown_tiers = applies_to_tiers - known_tiers
    if unknown_tiers:
        raise DataValidationError(f"{context} references unknown tiers: {sorted(unknown_tiers)}")
    if not applies_to and not applies_to_tiers:
        raise DataValidationError(f"{context} must apply to lines or tiers")
    modifiers = raw.get("modifiers")
    if not isinstance(modifiers, Mapping) or not modifiers:
        raise DataValidationError(f"{context}.modifiers must be a non-empty mapping")
    hp = modifiers.get("hp", 0)
    hp_multiplier = modifiers.get("hp_multiplier", 1)
    if not isinstance(hp, (int, float)):
        raise DataValidationError(f"{context}.modifiers.hp must be numeric")
    if not isinstance(hp_multiplier, (int, float)):
        raise DataValidationError(f"{context}.modifiers.hp_multiplier must be numeric")
    attacks = _parse_optional_mapping(modifiers.get("attacks"), f"{context}.modifiers.attacks")
    armors = _parse_optional_mapping(modifiers.get("armors"), f"{context}.modifiers.armors")
    cost_multipliers = _parse_optional_mapping(
        modifiers.get("cost_multipliers"), f"{context}.modifiers.cost_multipliers"
    )
    if set(cost_multipliers) - {"food", "wood", "gold", "stone"}:
        raise DataValidationError(f"{context}.modifiers.cost_multipliers has unknown resources")
    if any(not isfinite(value) or value < 0 for value in cost_multipliers.values()):
        raise DataValidationError(f"{context}.modifiers.cost_multipliers must be finite and non-negative")
    if not hp and hp_multiplier == 1 and not attacks and not armors and not any(
        value != 1 for value in cost_multipliers.values()
    ):
        raise DataValidationError(f"{context} has no effective modifier")
    source = _required_text(raw, "source", context)
    _validate_source(source, context)
    return CivilizationBonus(
        id=_required_text(raw, "id", context),
        description=_required_text(raw, "description", context),
        applies_to=applies_to,
        applies_to_tiers=applies_to_tiers,
        hp=float(hp),
        hp_multiplier=float(hp_multiplier),
        cost_multipliers=cost_multipliers,
        attacks=attacks,
        armors=armors,
        source=source,
    )


def _string_list(
    raw: Mapping[str, Any],
    key: str,
    context: str,
    *,
    required: bool = True,
) -> tuple[str, ...]:
    value = raw.get(key)
    if value is None and not required:
        return ()
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise DataValidationError(f"{context}.{key} must be a list")
    result: list[str] = []
    for index, item in enumerate(value):
        if not isinstance(item, str) or not item.strip():
            raise DataValidationError(f"{context}.{key}[{index}] must be non-empty text")
        result.append(item.strip())
    if required and not result:
        raise DataValidationError(f"{context}.{key} cannot be empty")
    return tuple(result)


def _parse_civilizations(
    raw: Any,
    lines: Mapping[str, UnitLine],
    upgrades: Mapping[str, Upgrade],
) -> dict[str, CombatCivilization]:
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        raise DataValidationError("civilizations must be a list")
    civilizations: dict[str, CombatCivilization] = {}
    known_tiers = {line_id: {tier.id for tier in line.tiers} for line_id, line in lines.items()}
    for index, item in enumerate(raw):
        context = f"civilizations[{index}]"
        if not isinstance(item, Mapping):
            raise DataValidationError(f"{context} must be a mapping")
        civ_id = _required_text(item, "id", context)
        if civ_id == "generic":
            raise DataValidationError("generic is reserved for the synthesized all-tech civilization")
        if civ_id in civilizations:
            raise DataValidationError(f"Duplicate civilization id: {civ_id}")
        raw_tiers = item.get("available_tiers")
        if not isinstance(raw_tiers, Mapping) or not raw_tiers:
            raise DataValidationError(f"{context}.available_tiers must be a non-empty mapping")
        available_tiers: dict[str, tuple[str, ...]] = {}
        for line_id, tier_ids_raw in raw_tiers.items():
            if not isinstance(line_id, str) or line_id not in lines:
                raise DataValidationError(f"{context}.available_tiers references unknown line: {line_id}")
            tier_ids = _string_list(raw_tiers, line_id, f"{context}.available_tiers")
            unknown = set(tier_ids) - known_tiers[line_id]
            if unknown:
                raise DataValidationError(
                    f"{context}.available_tiers.{line_id} references unknown tiers: {sorted(unknown)}"
                )
            available_tiers[line_id] = tuple(
                tier.id for tier in lines[line_id].tiers if tier.id in set(tier_ids)
            )
        technology_ids = frozenset(_string_list(item, "technologies", context))
        unknown_upgrades = technology_ids - upgrades.keys()
        if unknown_upgrades:
            raise DataValidationError(f"{context}.technologies references unknown upgrades: {sorted(unknown_upgrades)}")
        bonuses_raw = item.get("bonuses", [])
        if not isinstance(bonuses_raw, Sequence) or isinstance(bonuses_raw, (str, bytes)):
            raise DataValidationError(f"{context}.bonuses must be a list")
        bonuses = tuple(
            _parse_bonus(bonus, f"{context}.bonuses[{bonus_index}]", lines)
            for bonus_index, bonus in enumerate(bonuses_raw)
        )
        source = _required_text(item, "source", context)
        _validate_source(source, context)
        civilizations[civ_id] = CombatCivilization(
            id=civ_id,
            name=_required_text(item, "name", context),
            available_tiers=MappingProxyType(available_tiers),
            technology_ids=technology_ids,
            bonuses=bonuses,
            source=source,
        )
    return civilizations


@lru_cache(maxsize=1)
def get_dataset() -> CombatDataset:
    return load_dataset(DEFAULT_DATA_PATH)


def resolve_unit(
    line_id: str,
    tier_id: str,
    upgrade_ids: Sequence[str] = (),
    *,
    age: str | None = None,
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
    if age is not None and _age_rank(tier.age) > _age_rank(age):
        raise ValueError(f"{tier.name} is not available in {age}")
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
        if age is not None and _age_rank(upgrade.age) > _age_rank(age):
            raise ValueError(f"{upgrade.name} is not available in {age}")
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


def _bonus_applies(bonus: CivilizationBonus, line_id: str, tier_id: str) -> bool:
    return line_id in bonus.applies_to or tier_id in bonus.applies_to_tiers


def _apply_bonus(unit: ResolvedUnit, bonus: CivilizationBonus) -> ResolvedUnit:
    hp = (unit.hp + bonus.hp) * bonus.hp_multiplier
    attacks = dict(unit.attacks)
    armors = dict(unit.armors)
    for armor_class, amount in bonus.attacks.items():
        attacks[armor_class] = attacks.get(armor_class, 0) + amount
    for armor_class, amount in bonus.armors.items():
        armors[armor_class] = armors.get(armor_class, MISSING_ARMOR) + amount
    return ResolvedUnit(
        line_id=unit.line_id,
        tier_id=unit.tier_id,
        line_name=unit.line_name,
        name=unit.name,
        building=unit.building,
        age=unit.age,
        hp=hp,
        attacks=MappingProxyType(attacks),
        armors=MappingProxyType(armors),
        costs=ResourceCost(
            **{
                resource: getattr(unit.costs, resource) * bonus.cost_multipliers.get(resource, 1)
                for resource in ("food", "wood", "gold", "stone")
            }
        ),
        upgrade_ids=unit.upgrade_ids,
        upgrade_names=unit.upgrade_names,
        civilization_id=unit.civilization_id,
        civilization_name=unit.civilization_name,
        bonus_ids=unit.bonus_ids + (bonus.id,),
        bonus_descriptions=unit.bonus_descriptions + (bonus.description,),
    )


def resolve_civilization_unit(
    civilization_id: str,
    line_id: str,
    tier_id: str,
    upgrade_ids: Sequence[str] = (),
    *,
    age: str | None = None,
    dataset: CombatDataset | None = None,
) -> ResolvedUnit:
    """Resolve a unit for one civilization, enforcing that civ's unit and tech access."""

    data = dataset or get_dataset()
    if civilization_id != "generic":
        tier_ids = data.tier_ids_for(civilization_id, line_id, age)
        civilization = data.civilization(civilization_id)
        if tier_id not in tier_ids:
            raise ValueError(f"{civilization.name} cannot field {tier_id}")
        unavailable_upgrades = set(upgrade_ids) - civilization.technology_ids
        if unavailable_upgrades:
            raise ValueError(
                f"{civilization.name} cannot research upgrades: {sorted(unavailable_upgrades)}"
            )
    unit = resolve_unit(line_id, tier_id, upgrade_ids, age=age, dataset=data)
    unit = ResolvedUnit(
        line_id=unit.line_id,
        tier_id=unit.tier_id,
        line_name=unit.line_name,
        name=unit.name,
        building=unit.building,
        age=unit.age,
        hp=unit.hp,
        attacks=unit.attacks,
        armors=unit.armors,
        costs=unit.costs,
        upgrade_ids=unit.upgrade_ids,
        upgrade_names=unit.upgrade_names,
        civilization_id=civilization_id,
        civilization_name=data.civilization_name(civilization_id),
    )
    if civilization_id == "generic":
        return unit
    for bonus in data.civilization(civilization_id).bonuses:
        if _bonus_applies(bonus, line_id, tier_id):
            unit = _apply_bonus(unit, bonus)
    return unit


def calculate_damage(attacker: ResolvedUnit, defender: ResolvedUnit) -> DamageResult:
    """Calculate one successful primary hit, without terrain, splash, or accuracy."""

    contributions: dict[str, float] = {}
    for armor_class, attack in attacker.attacks.items():
        # Negative bonus attacks (e.g. gunpowder vs. Condottieri) only apply
        # when the defender actually belongs to that armor class.
        if attack < 0 and armor_class not in defender.armors:
            continue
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
