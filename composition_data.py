"""Data loading for late-game civilization composition modeling."""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping, Sequence

import yaml

from damage_calculations import (
    MISSING_ARMOR,
    CombatDataset,
    DataValidationError,
    ResolvedUnit,
    get_dataset,
    resolve_unit,
)


DEFAULT_COMPOSITION_DATA_PATH = Path(__file__).parent / "data" / "compositions.yaml"
ALLOWED_MODIFIERS = frozenset(
    {
        "accuracy",
        "accuracy_multiplier",
        "armors",
        "attacks",
        "hp",
        "hp_multiplier",
        "minimum_range",
        "population",
        "population_multiplier",
        "range",
        "reload_time",
        "reload_time_multiplier",
        "speed",
        "speed_multiplier",
    }
)


@dataclass(frozen=True)
class TacticalStats:
    range: float
    minimum_range: float
    speed: float
    reload_time: float
    accuracy: float
    population: float


@dataclass(frozen=True)
class UnitProfile:
    id: str
    line_id: str
    tier_id: str
    stats: TacticalStats
    tags: frozenset[str]
    source: str


@dataclass(frozen=True)
class TechnologyEffect:
    id: str
    technology_id: str
    name: str
    applies_to_tags: frozenset[str]
    applies_to_unit_profiles: frozenset[str]
    modifiers: Mapping[str, Any]
    source: str


@dataclass(frozen=True)
class CivilizationBonus:
    id: str
    description: str
    applies_to_tags: frozenset[str]
    applies_to_unit_profiles: frozenset[str]
    modifiers: Mapping[str, Any]
    source: str


@dataclass(frozen=True)
class Civilization:
    id: str
    name: str
    focus: str
    unit_profile_ids: tuple[str, ...]
    technology_ids: frozenset[str]
    missing_relevant_technology_ids: frozenset[str]
    bonuses: tuple[CivilizationBonus, ...]
    source: str


@dataclass(frozen=True)
class CompositionDataset:
    schema_version: int
    game: str
    snapshot_date: str
    notes: str
    unit_profiles: Mapping[str, UnitProfile]
    technology_effects: Mapping[str, TechnologyEffect]
    civilizations: Mapping[str, Civilization]

    def units_for(self, civilization_id: str) -> tuple[UnitProfile, ...]:
        try:
            civilization = self.civilizations[civilization_id]
        except KeyError as exc:
            raise KeyError(f"Unknown civilization: {civilization_id}") from exc
        return tuple(self.unit_profiles[unit_id] for unit_id in civilization.unit_profile_ids)


@dataclass(frozen=True)
class ResolvedCompositionUnit:
    civilization_id: str
    civilization_name: str
    profile_id: str
    profile: UnitProfile
    combat: ResolvedUnit
    tactical: TacticalStats
    applied_combat_upgrade_ids: tuple[str, ...]
    applied_tactical_effect_ids: tuple[str, ...]
    applied_bonus_ids: tuple[str, ...]

    @property
    def name(self) -> str:
        return self.combat.name

    @property
    def hp(self) -> float:
        return self.combat.hp

    @property
    def range(self) -> float:
        return self.tactical.range

    @property
    def speed(self) -> float:
        return self.tactical.speed

    @property
    def reload_time(self) -> float:
        return self.tactical.reload_time

    @property
    def accuracy(self) -> float:
        return self.tactical.accuracy


def _required_text(raw: Mapping[str, Any], key: str, context: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip():
        raise DataValidationError(f"{context}.{key} must be non-empty text")
    return value.strip()


def _source(raw: Mapping[str, Any], context: str) -> str:
    source = _required_text(raw, "source", context)
    if not source.startswith("https://ageofempires.fandom.com/wiki/"):
        raise DataValidationError(f"{context}.source must be an Age of Empires Wiki URL")
    return source


def _number(raw: Mapping[str, Any], key: str, context: str, *, minimum: float = 0) -> float:
    value = raw.get(key)
    if not isinstance(value, (int, float)) or value < minimum:
        raise DataValidationError(f"{context}.{key} must be a number >= {minimum}")
    return float(value)


def _string_list(raw: Mapping[str, Any], key: str, context: str, *, required: bool = True) -> tuple[str, ...]:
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


def _modifiers(raw: Mapping[str, Any], context: str) -> Mapping[str, Any]:
    value = raw.get("modifiers", {})
    if not isinstance(value, Mapping):
        raise DataValidationError(f"{context}.modifiers must be a mapping")
    parsed: dict[str, Any] = {}
    for key, amount in value.items():
        if not isinstance(key, str) or not key:
            raise DataValidationError(f"{context}.modifiers contains an invalid key")
        if key not in ALLOWED_MODIFIERS:
            raise DataValidationError(f"{context}.modifiers.{key} is not supported")
        if key in {"attacks", "armors"}:
            parsed[key] = _numeric_mapping(amount, f"{context}.modifiers.{key}")
            continue
        if not isinstance(amount, (int, float)):
            raise DataValidationError(f"{context}.modifiers.{key} must be numeric")
        parsed[key] = float(amount)
    return MappingProxyType(parsed)


def _numeric_mapping(raw: Any, context: str) -> Mapping[str, float]:
    if not isinstance(raw, Mapping):
        raise DataValidationError(f"{context} must be a mapping")
    parsed: dict[str, float] = {}
    for key, amount in raw.items():
        if not isinstance(key, str) or not key:
            raise DataValidationError(f"{context} contains an invalid armor-class name")
        if not isinstance(amount, (int, float)):
            raise DataValidationError(f"{context}.{key} must be numeric")
        parsed[key] = float(amount)
    return MappingProxyType(parsed)


def _validate_unique(ids: Sequence[str], context: str) -> None:
    duplicates = sorted({item for item in ids if ids.count(item) > 1})
    if duplicates:
        raise DataValidationError(f"{context} contains duplicates: {duplicates}")


def _parse_unit_profiles(raw: Any, combat_data: CombatDataset) -> dict[str, UnitProfile]:
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        raise DataValidationError("unit_profiles must be a list")
    profiles: dict[str, UnitProfile] = {}
    for index, item in enumerate(raw):
        context = f"unit_profiles[{index}]"
        if not isinstance(item, Mapping):
            raise DataValidationError(f"{context} must be a mapping")
        profile_id = _required_text(item, "id", context)
        if profile_id in profiles:
            raise DataValidationError(f"Duplicate unit profile id: {profile_id}")
        line_id = _required_text(item, "line_id", context)
        tier_id = _required_text(item, "tier_id", context)
        try:
            line = combat_data.lines[line_id]
        except KeyError as exc:
            raise DataValidationError(f"{context} references unknown line: {line_id}") from exc
        if not any(tier.id == tier_id for tier in line.tiers):
            raise DataValidationError(f"{context} references unknown tier {tier_id!r} for {line_id!r}")
        stats = TacticalStats(
            range=_number(item, "range", context),
            minimum_range=_number(item, "minimum_range", context),
            speed=_number(item, "speed", context, minimum=0.01),
            reload_time=_number(item, "reload_time", context, minimum=0.01),
            accuracy=_number(item, "accuracy", context),
            population=_number(item, "population", context, minimum=0.01),
        )
        if stats.minimum_range > stats.range:
            raise DataValidationError(f"{context}.minimum_range cannot exceed range")
        if stats.accuracy > 1:
            raise DataValidationError(f"{context}.accuracy cannot exceed 1")
        profiles[profile_id] = UnitProfile(
            id=profile_id,
            line_id=line_id,
            tier_id=tier_id,
            stats=stats,
            tags=frozenset(_string_list(item, "tags", context)),
            source=_source(item, context),
        )
    return profiles


def _parse_technology_effects(raw: Any, unit_profile_ids: set[str]) -> dict[str, TechnologyEffect]:
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        raise DataValidationError("technology_effects must be a list")
    effects: dict[str, TechnologyEffect] = {}
    for index, item in enumerate(raw):
        context = f"technology_effects[{index}]"
        if not isinstance(item, Mapping):
            raise DataValidationError(f"{context} must be a mapping")
        effect_id = _required_text(item, "id", context)
        if effect_id in effects:
            raise DataValidationError(f"Duplicate technology effect id: {effect_id}")
        applies_to_profiles = frozenset(_string_list(item, "applies_to_unit_profiles", context, required=False))
        unknown_profiles = applies_to_profiles - unit_profile_ids
        if unknown_profiles:
            raise DataValidationError(f"{context} references unknown unit profiles: {sorted(unknown_profiles)}")
        applies_to_tags = frozenset(_string_list(item, "applies_to_tags", context, required=False))
        if not applies_to_profiles and not applies_to_tags:
            raise DataValidationError(f"{context} must apply to tags or unit profiles")
        effects[effect_id] = TechnologyEffect(
            id=effect_id,
            technology_id=_required_text(item, "technology_id", context),
            name=_required_text(item, "name", context),
            applies_to_tags=applies_to_tags,
            applies_to_unit_profiles=applies_to_profiles,
            modifiers=_modifiers(item, context),
            source=_source(item, context),
        )
    return effects


def _parse_bonus(raw: Any, unit_profile_ids: set[str], context: str) -> CivilizationBonus:
    if not isinstance(raw, Mapping):
        raise DataValidationError(f"{context} must be a mapping")
    applies_to_profiles = frozenset(_string_list(raw, "applies_to_unit_profiles", context, required=False))
    unknown_profiles = applies_to_profiles - unit_profile_ids
    if unknown_profiles:
        raise DataValidationError(f"{context} references unknown unit profiles: {sorted(unknown_profiles)}")
    applies_to_tags = frozenset(_string_list(raw, "applies_to_tags", context, required=False))
    if not applies_to_profiles and not applies_to_tags:
        raise DataValidationError(f"{context} must apply to tags or unit profiles")
    return CivilizationBonus(
        id=_required_text(raw, "id", context),
        description=_required_text(raw, "description", context),
        applies_to_tags=applies_to_tags,
        applies_to_unit_profiles=applies_to_profiles,
        modifiers=_modifiers(raw, context),
        source=_source(raw, context),
    )


def _parse_civilizations(raw: Any, unit_profile_ids: set[str], technology_ids: set[str]) -> dict[str, Civilization]:
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        raise DataValidationError("civilizations must be a list")
    civilizations: dict[str, Civilization] = {}
    for index, item in enumerate(raw):
        context = f"civilizations[{index}]"
        if not isinstance(item, Mapping):
            raise DataValidationError(f"{context} must be a mapping")
        civ_id = _required_text(item, "id", context)
        if civ_id in civilizations:
            raise DataValidationError(f"Duplicate civilization id: {civ_id}")
        unit_ids = _string_list(item, "unit_profiles", context)
        _validate_unique(unit_ids, f"{context}.unit_profiles")
        unknown_units = set(unit_ids) - unit_profile_ids
        if unknown_units:
            raise DataValidationError(f"{context} references unknown unit profiles: {sorted(unknown_units)}")
        civ_technologies = frozenset(_string_list(item, "technologies", context))
        missing = frozenset(_string_list(item, "missing_relevant_technologies", context, required=False))
        unresolved_technologies = civ_technologies - technology_ids
        if unresolved_technologies:
            raise DataValidationError(
                f"{context} references technologies without combat or tactical data: {sorted(unresolved_technologies)}"
            )
        bonuses_raw = item.get("bonuses", [])
        if not isinstance(bonuses_raw, Sequence) or isinstance(bonuses_raw, (str, bytes)):
            raise DataValidationError(f"{context}.bonuses must be a list")
        bonuses = tuple(
            _parse_bonus(bonus, unit_profile_ids, f"{context}.bonuses[{bonus_index}]")
            for bonus_index, bonus in enumerate(bonuses_raw)
        )
        _validate_unique([bonus.id for bonus in bonuses], f"{context}.bonuses")
        civilizations[civ_id] = Civilization(
            id=civ_id,
            name=_required_text(item, "name", context),
            focus=_required_text(item, "focus", context),
            unit_profile_ids=tuple(unit_ids),
            technology_ids=civ_technologies,
            missing_relevant_technology_ids=missing,
            bonuses=bonuses,
            source=_source(item, context),
        )
    return civilizations


def load_composition_dataset(
    path: str | Path = DEFAULT_COMPOSITION_DATA_PATH,
    *,
    combat_data: CombatDataset | None = None,
) -> CompositionDataset:
    """Load and validate the late-game composition dataset."""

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

    combat_dataset = combat_data or get_dataset()
    unit_profiles = _parse_unit_profiles(raw.get("unit_profiles"), combat_dataset)
    technology_effects = _parse_technology_effects(raw.get("technology_effects"), set(unit_profiles))
    known_technology_ids = set(combat_dataset.upgrades) | {
        effect.technology_id for effect in technology_effects.values()
    }
    civilizations = _parse_civilizations(raw.get("civilizations"), set(unit_profiles), known_technology_ids)

    return CompositionDataset(
        schema_version=1,
        game=_required_text(metadata, "game", "metadata"),
        snapshot_date=_required_text(metadata, "snapshot_date", "metadata"),
        notes=_required_text(metadata, "notes", "metadata"),
        unit_profiles=MappingProxyType(unit_profiles),
        technology_effects=MappingProxyType(technology_effects),
        civilizations=MappingProxyType(civilizations),
    )


@lru_cache(maxsize=1)
def get_composition_dataset() -> CompositionDataset:
    return load_composition_dataset(DEFAULT_COMPOSITION_DATA_PATH)


def _applies_to_profile(
    profile: UnitProfile,
    *,
    applies_to_profiles: frozenset[str],
    applies_to_tags: frozenset[str],
) -> bool:
    return profile.id in applies_to_profiles or (
        bool(applies_to_tags) and applies_to_tags <= profile.tags
    )


def _apply_combat_modifiers(unit: ResolvedUnit, modifiers: Mapping[str, Any]) -> ResolvedUnit:
    hp = unit.hp + modifiers.get("hp", 0)
    hp *= modifiers.get("hp_multiplier", 1)
    attacks = dict(unit.attacks)
    armors = dict(unit.armors)
    attack_modifiers = modifiers.get("attacks", {})
    armor_modifiers = modifiers.get("armors", {})
    if isinstance(attack_modifiers, Mapping):
        for armor_class, amount in attack_modifiers.items():
            attacks[armor_class] = attacks.get(armor_class, 0) + amount
    if isinstance(armor_modifiers, Mapping):
        for armor_class, amount in armor_modifiers.items():
            armors[armor_class] = armors.get(armor_class, MISSING_ARMOR) + amount
    return replace(unit, hp=hp, attacks=MappingProxyType(attacks), armors=MappingProxyType(armors))


def _apply_tactical_modifiers(stats: TacticalStats, modifiers: Mapping[str, Any]) -> TacticalStats:
    range_value = stats.range + modifiers.get("range", 0)
    minimum_range = stats.minimum_range + modifiers.get("minimum_range", 0)
    speed = (stats.speed + modifiers.get("speed", 0)) * modifiers.get("speed_multiplier", 1)
    reload_time = (stats.reload_time + modifiers.get("reload_time", 0)) * modifiers.get(
        "reload_time_multiplier", 1
    )
    accuracy = stats.accuracy
    if "accuracy" in modifiers:
        accuracy = modifiers["accuracy"]
    accuracy *= modifiers.get("accuracy_multiplier", 1)
    population = (stats.population + modifiers.get("population", 0)) * modifiers.get(
        "population_multiplier", 1
    )
    return TacticalStats(
        range=range_value,
        minimum_range=minimum_range,
        speed=speed,
        reload_time=reload_time,
        accuracy=accuracy,
        population=population,
    )


def _validate_resolved_tactical(stats: TacticalStats, context: str) -> None:
    if stats.range < 0:
        raise ValueError(f"{context} resolved to a negative range")
    if stats.minimum_range < 0 or stats.minimum_range > stats.range:
        raise ValueError(f"{context} resolved to an invalid minimum range")
    if stats.speed <= 0:
        raise ValueError(f"{context} resolved to a non-positive speed")
    if stats.reload_time <= 0:
        raise ValueError(f"{context} resolved to a non-positive reload time")
    if not 0 <= stats.accuracy <= 1:
        raise ValueError(f"{context} resolved to an accuracy outside [0, 1]")
    if stats.population <= 0:
        raise ValueError(f"{context} resolved to a non-positive population")


def resolve_civilization_unit(
    civilization_id: str,
    unit_profile_id: str,
    *,
    composition_data: CompositionDataset | None = None,
    combat_data: CombatDataset | None = None,
) -> ResolvedCompositionUnit:
    """Resolve a post-Imperial civ-specific unit profile into combat and tactical stats."""

    composition_dataset = composition_data or get_composition_dataset()
    combat_dataset = combat_data or get_dataset()
    try:
        civilization = composition_dataset.civilizations[civilization_id]
    except KeyError as exc:
        raise ValueError(f"Unknown civilization: {civilization_id}") from exc
    try:
        profile = composition_dataset.unit_profiles[unit_profile_id]
    except KeyError as exc:
        raise ValueError(f"Unknown unit profile: {unit_profile_id}") from exc
    if unit_profile_id not in civilization.unit_profile_ids:
        raise ValueError(f"{civilization.name} cannot field {unit_profile_id}")

    # This snapshot can define its own combat effect for research that is also
    # added to the damage dataset later. Prefer the explicit composition effect
    # for that profile so the same technology is not applied twice.
    composition_combat_techs = {
        effect.technology_id
        for effect in composition_dataset.technology_effects.values()
        if {"hp", "hp_multiplier", "attacks", "armors"} & effect.modifiers.keys()
        and _applies_to_profile(
            profile,
            applies_to_profiles=effect.applies_to_unit_profiles,
            applies_to_tags=effect.applies_to_tags,
        )
    }
    combat_upgrade_ids = tuple(
        upgrade.id
        for upgrade in combat_dataset.upgrades.values()
        if upgrade.id in civilization.technology_ids and profile.line_id in upgrade.applies_to
        and upgrade.id not in composition_combat_techs
    )
    combat = resolve_unit(
        profile.line_id,
        profile.tier_id,
        combat_upgrade_ids,
        dataset=combat_dataset,
    )
    tactical = profile.stats

    applied_effect_ids: list[str] = []
    for effect in composition_dataset.technology_effects.values():
        if effect.technology_id not in civilization.technology_ids:
            continue
        if not _applies_to_profile(
            profile,
            applies_to_profiles=effect.applies_to_unit_profiles,
            applies_to_tags=effect.applies_to_tags,
        ):
            continue
        combat = _apply_combat_modifiers(combat, effect.modifiers)
        tactical = _apply_tactical_modifiers(tactical, effect.modifiers)
        applied_effect_ids.append(effect.id)

    applied_bonus_ids: list[str] = []
    for bonus in civilization.bonuses:
        if not _applies_to_profile(
            profile,
            applies_to_profiles=bonus.applies_to_unit_profiles,
            applies_to_tags=bonus.applies_to_tags,
        ):
            continue
        combat = _apply_combat_modifiers(combat, bonus.modifiers)
        tactical = _apply_tactical_modifiers(tactical, bonus.modifiers)
        applied_bonus_ids.append(bonus.id)

    _validate_resolved_tactical(tactical, f"{civilization.id}.{profile.id}")
    if combat.hp <= 0:
        raise ValueError(f"{civilization.id}.{profile.id} resolved to non-positive HP")
    return ResolvedCompositionUnit(
        civilization_id=civilization.id,
        civilization_name=civilization.name,
        profile_id=profile.id,
        profile=profile,
        combat=combat,
        tactical=tactical,
        applied_combat_upgrade_ids=combat_upgrade_ids,
        applied_tactical_effect_ids=tuple(applied_effect_ids),
        applied_bonus_ids=tuple(applied_bonus_ids),
    )


def resolve_civilization_roster(
    civilization_id: str,
    *,
    composition_data: CompositionDataset | None = None,
    combat_data: CombatDataset | None = None,
) -> tuple[ResolvedCompositionUnit, ...]:
    """Resolve every configured post-Imperial unit profile available to a civilization."""

    composition_dataset = composition_data or get_composition_dataset()
    try:
        civilization = composition_dataset.civilizations[civilization_id]
    except KeyError as exc:
        raise ValueError(f"Unknown civilization: {civilization_id}") from exc
    return tuple(
        resolve_civilization_unit(
            civilization.id,
            profile_id,
            composition_data=composition_dataset,
            combat_data=combat_data,
        )
        for profile_id in civilization.unit_profile_ids
    )
