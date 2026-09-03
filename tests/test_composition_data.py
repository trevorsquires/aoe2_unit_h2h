from pathlib import Path

import pytest
import yaml

from composition_data import (
    load_composition_dataset,
    resolve_civilization_roster,
    resolve_civilization_unit,
)
from damage_calculations import DataValidationError


@pytest.fixture(scope="module")
def data():
    return load_composition_dataset()


def test_phase_zero_dataset_contains_franks_vietnamese_and_hindustanis(data):
    assert set(data.civilizations) == {"franks", "vietnamese", "hindustanis"}
    assert data.civilizations["franks"].focus == "cavalry"
    assert data.civilizations["vietnamese"].focus == "archers"
    assert data.civilizations["hindustanis"].focus == "camels and gunpowder"


def test_franks_capture_cavalry_identity_and_missing_late_game_options(data):
    franks = data.civilizations["franks"]
    assert "paladin" in franks.unit_profile_ids
    assert "elite_throwing_axeman" in franks.unit_profile_ids
    assert "bloodlines" not in franks.technology_ids
    assert "bracer" in franks.missing_relevant_technology_ids
    assert franks.bonuses[0].modifiers["hp_multiplier"] == 1.2


def test_vietnamese_capture_archer_identity_and_missing_cavalry_power(data):
    vietnamese = data.civilizations["vietnamese"]
    assert "arbalester" in vietnamese.unit_profile_ids
    assert "imperial_skirmisher" in vietnamese.unit_profile_ids
    assert "elite_rattan_archer" in vietnamese.unit_profile_ids
    assert "bracer" in vietnamese.technology_ids
    assert "bloodlines" in vietnamese.technology_ids
    assert "blast_furnace" in vietnamese.missing_relevant_technology_ids
    assert "paladin" in vietnamese.missing_relevant_technology_ids


def test_hindustanis_capture_camel_gunpowder_and_ghulam_identity(data):
    hindustanis = data.civilizations["hindustanis"]

    assert "imperial_camel_rider" in hindustanis.unit_profile_ids
    assert "elite_ghulam" in hindustanis.unit_profile_ids
    assert "hand_cannoneer" in hindustanis.unit_profile_ids
    assert "shatagni" in hindustanis.technology_ids
    assert "plate_mail" not in hindustanis.technology_ids
    assert "arbalester" in hindustanis.missing_relevant_technology_ids
    assert "halberdier" in hindustanis.missing_relevant_technology_ids


def test_unit_profiles_reference_existing_combat_tiers(data):
    paladin = data.unit_profiles["paladin"]
    imperial_skirmisher = data.unit_profiles["imperial_skirmisher"]
    elite_ghulam = data.unit_profiles["elite_ghulam"]
    imperial_camel = data.unit_profiles["imperial_camel_rider"]

    assert paladin.line_id == "knight"
    assert paladin.tier_id == "paladin"
    assert paladin.stats.speed == 1.35
    assert imperial_skirmisher.line_id == "skirmisher"
    assert imperial_skirmisher.tier_id == "imperial_skirmisher"
    assert imperial_skirmisher.stats.range == 5
    assert elite_ghulam.line_id == "ghulam"
    assert elite_ghulam.tier_id == "elite_ghulam"
    assert elite_ghulam.stats.speed == 1.2
    assert imperial_camel.line_id == "imperial_camel_rider"
    assert imperial_camel.tier_id == "imperial_camel_rider"


def test_rejects_unknown_unit_profile_reference(tmp_path: Path):
    raw = yaml.safe_load(Path("data/aoe2_lategame_2026-07-12.yaml").read_text(encoding="utf-8"))
    raw["civilizations"][0]["unit_profiles"].append("not_a_unit")
    invalid = tmp_path / "invalid.yaml"
    invalid.write_text(yaml.safe_dump(raw), encoding="utf-8")

    with pytest.raises(DataValidationError, match="unknown unit profiles"):
        load_composition_dataset(invalid)


def test_rejects_technology_without_combat_or_tactical_data(tmp_path: Path):
    raw = yaml.safe_load(Path("data/aoe2_lategame_2026-07-12.yaml").read_text(encoding="utf-8"))
    raw["civilizations"][0]["technologies"].append("mystery_tech")
    invalid = tmp_path / "invalid.yaml"
    invalid.write_text(yaml.safe_dump(raw), encoding="utf-8")

    with pytest.raises(DataValidationError, match="without combat or tactical data"):
        load_composition_dataset(invalid)


def test_resolves_frank_paladin_without_bloodlines_but_with_civ_hp_bonus(data):
    paladin = resolve_civilization_unit("franks", "paladin", composition_data=data)

    assert paladin.name == "Paladin"
    assert paladin.hp == pytest.approx(192)
    assert paladin.combat.main_attack == 18
    assert paladin.combat.melee_armor == 5
    assert paladin.combat.pierce_armor == 7
    assert paladin.speed == pytest.approx(1.35 * 1.1)
    assert "bloodlines" not in paladin.applied_combat_upgrade_ids
    assert "franks_mounted_hp" in paladin.applied_bonus_ids
    assert "husbandry_speed" in paladin.applied_tactical_effect_ids


def test_resolves_vietnamese_arbalester_with_full_archer_upgrades_and_hp_bonus(data):
    arbalester = resolve_civilization_unit("vietnamese", "arbalester", composition_data=data)

    assert arbalester.hp == pytest.approx(48)
    assert arbalester.combat.main_attack == 10
    assert arbalester.combat.melee_armor == 3
    assert arbalester.combat.pierce_armor == 4
    assert arbalester.range == 8
    assert arbalester.accuracy == 1.0
    assert arbalester.applied_combat_upgrade_ids == (
        "fletching",
        "bodkin_arrow",
        "bracer",
        "chemistry",
        "padded_archer",
        "leather_archer",
        "ring_archer",
    )
    assert "vietnamese_archery_range_hp" in arbalester.applied_bonus_ids


def test_resolves_vietnamese_cavalier_with_bloodlines_but_without_blast_furnace(data):
    cavalier = resolve_civilization_unit("vietnamese", "cavalier", composition_data=data)

    assert cavalier.hp == 140
    assert cavalier.combat.main_attack == 14
    assert "bloodlines" in cavalier.applied_combat_upgrade_ids
    assert "blast_furnace" not in cavalier.applied_combat_upgrade_ids


def test_resolves_hindustanis_ghulam_with_available_infantry_upgrades(data):
    ghulam = resolve_civilization_unit("hindustanis", "elite_ghulam", composition_data=data)

    assert ghulam.name == "Elite Ghulam"
    assert ghulam.hp == 70
    assert ghulam.combat.main_attack == 15
    assert ghulam.combat.melee_armor == 2
    assert ghulam.combat.pierce_armor == 8
    assert ghulam.speed == pytest.approx(1.2 * 1.1)
    assert "plate_mail" not in ghulam.applied_combat_upgrade_ids
    assert "squires_speed" in ghulam.applied_tactical_effect_ids


def test_resolves_hindustanis_hand_cannoneer_with_shatagni_and_gunpowder_armor(data):
    hand_cannoneer = resolve_civilization_unit(
        "hindustanis", "hand_cannoneer", composition_data=data
    )

    assert hand_cannoneer.combat.main_attack == 17
    assert hand_cannoneer.combat.melee_armor == 5
    assert hand_cannoneer.combat.pierce_armor == 5
    assert hand_cannoneer.range == 9
    assert "shatagni_range" in hand_cannoneer.applied_tactical_effect_ids
    assert "hindustanis_gunpowder_armor" in hand_cannoneer.applied_bonus_ids


def test_resolves_hindustanis_imperial_camel_with_attack_speed_bonus(data):
    imperial_camel = resolve_civilization_unit(
        "hindustanis", "imperial_camel_rider", composition_data=data
    )

    assert imperial_camel.hp == 160
    assert imperial_camel.combat.main_attack == 12
    assert imperial_camel.combat.melee_armor == 3
    assert imperial_camel.combat.pierce_armor == 4
    assert imperial_camel.combat.attacks["standard_buildings"] == 2
    assert imperial_camel.speed == pytest.approx(1.45 * 1.1)
    assert imperial_camel.reload_time == pytest.approx(2.0 / 1.2)
    assert "hindustanis_camel_attack_speed" in imperial_camel.applied_bonus_ids


def test_resolves_unique_technology_effects(data):
    axeman = resolve_civilization_unit("franks", "elite_throwing_axeman", composition_data=data)
    elephant = resolve_civilization_unit("vietnamese", "elite_battle_elephant", composition_data=data)

    assert axeman.range == 6
    assert "bearded_axe_range" in axeman.applied_tactical_effect_ids
    assert elephant.hp == 420
    assert "chatras_hp" in elephant.applied_tactical_effect_ids


def test_resolved_roster_contains_only_available_civ_units(data):
    franks = resolve_civilization_roster("franks", composition_data=data)
    vietnamese = resolve_civilization_roster("vietnamese", composition_data=data)

    assert {unit.profile_id for unit in franks} == set(data.civilizations["franks"].unit_profile_ids)
    assert {unit.profile_id for unit in vietnamese} == set(data.civilizations["vietnamese"].unit_profile_ids)
    assert {unit.profile_id for unit in resolve_civilization_roster("hindustanis", composition_data=data)} == set(
        data.civilizations["hindustanis"].unit_profile_ids
    )


def test_resolver_rejects_unavailable_unit_profile(data):
    with pytest.raises(ValueError, match="Franks cannot field arbalester"):
        resolve_civilization_unit("franks", "arbalester")
