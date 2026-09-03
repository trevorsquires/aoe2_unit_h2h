from pathlib import Path

import pytest
import yaml

from damage_calculations import (
    DataValidationError,
    calculate_damage,
    load_dataset,
    resolve_civilization_unit,
    resolve_unit,
)


@pytest.fixture(scope="module")
def data():
    return load_dataset()


def test_spearman_counter_damage_and_hits(data):
    spear = resolve_unit("spearman", "spearman", dataset=data)
    scout = resolve_unit("scout_cavalry", "scout_cavalry", dataset=data)

    result = calculate_damage(spear, scout)

    assert result.damage == 18
    assert result.contributions == {"melee": 3, "cavalry": 15}
    assert result.hits_to_kill == 3


def test_skirmisher_counter_damage(data):
    elite_skirmisher = resolve_unit("skirmisher", "elite_skirmisher", dataset=data)
    arbalester = resolve_unit("archer", "arbalester", dataset=data)

    assert calculate_damage(elite_skirmisher, arbalester).damage == 7
    assert calculate_damage(arbalester, elite_skirmisher).damage == 2


def test_minimum_damage_rule(data):
    archer = resolve_unit("archer", "archer", dataset=data)
    ram = resolve_unit("ram", "battering_ram", dataset=data)

    result = calculate_damage(archer, ram)

    assert result.damage == 1
    assert result.hits_to_kill == 175
    assert result.resource_loss_total == pytest.approx(235 / 175)


def test_attack_armor_and_hp_upgrades_are_independent(data):
    knight = resolve_unit(
        "knight",
        "knight",
        ["blast_furnace", "plate_barding", "bloodlines"],
        dataset=data,
    )

    assert knight.main_attack == 12
    assert knight.hp == 120
    assert knight.melee_armor == 3
    assert knight.pierce_armor == 4
    assert knight.costs.total == 135


def test_villager_loads_with_loom(data):
    villager = resolve_unit("villager", "villager", dataset=data)
    loomed_villager = resolve_unit("villager", "villager", ["loom"], dataset=data)

    assert villager.hp == 25
    assert villager.main_attack == 3
    assert villager.costs.total == 50
    assert loomed_villager.hp == 40
    assert loomed_villager.melee_armor == 1
    assert loomed_villager.pierce_armor == 2


def test_champi_line_loads_and_uses_infantry_upgrades(data):
    champi_scout = resolve_unit("champi", "champi_scout", dataset=data)
    elite_champi = resolve_unit(
        "champi",
        "elite_champi_warrior",
        ["forging", "iron_casting", "blast_furnace", "plate_mail"],
        dataset=data,
    )
    ram = resolve_unit("ram", "battering_ram", dataset=data)

    assert champi_scout.hp == 35
    assert champi_scout.main_attack == 3
    assert champi_scout.pierce_armor == 2
    assert elite_champi.main_attack == 15
    assert elite_champi.melee_armor == 1
    assert elite_champi.pierce_armor == 6
    assert calculate_damage(resolve_unit("champi", "champi_warrior", dataset=data), ram).damage == 15


def test_steppe_lancer_line_loads_and_uses_cavalry_upgrades(data):
    steppe_lancer = resolve_unit("steppe_lancer", "steppe_lancer", dataset=data)
    elite_steppe_lancer = resolve_unit(
        "steppe_lancer",
        "elite_steppe_lancer",
        [
            "forging",
            "iron_casting",
            "blast_furnace",
            "scale_barding",
            "chain_barding",
            "plate_barding",
            "bloodlines",
        ],
        dataset=data,
    )
    pikeman = resolve_unit("spearman", "pikeman", dataset=data)

    assert steppe_lancer.hp == 60
    assert steppe_lancer.main_attack == 9
    assert steppe_lancer.melee_armor == 0
    assert steppe_lancer.pierce_armor == 1
    assert steppe_lancer.costs.total == 110
    assert elite_steppe_lancer.hp == 100
    assert elite_steppe_lancer.main_attack == 15
    assert elite_steppe_lancer.melee_armor == 3
    assert elite_steppe_lancer.pierce_armor == 6
    assert calculate_damage(pikeman, steppe_lancer).damage == 26


def test_bonus_upgrade_changes_damage(data):
    cavalry_archer = resolve_unit(
        "cavalry_archer", "cavalry_archer", ["parthian_tactics"], dataset=data
    )
    pikeman = resolve_unit("spearman", "pikeman", dataset=data)

    assert calculate_damage(cavalry_archer, pikeman).damage == 10


def test_unique_units_load_and_use_expected_upgrades(data):
    throwing_axeman = resolve_unit(
        "throwing_axeman",
        "throwing_axeman",
        ["forging", "chain_mail"],
        dataset=data,
    )
    knight = resolve_unit("knight", "knight", dataset=data)

    assert throwing_axeman.main_attack == 8
    assert throwing_axeman.melee_armor == 1
    assert throwing_axeman.pierce_armor == 1
    assert calculate_damage(throwing_axeman, knight).damage == 6


def test_huskarl_line_loads_and_counters_archers(data):
    elite_huskarl = resolve_unit(
        "huskarl",
        "elite_huskarl",
        ["forging", "iron_casting", "blast_furnace", "scale_mail", "chain_mail"],
        dataset=data,
    )
    arbalester = resolve_unit(
        "archer",
        "arbalester",
        ["fletching", "bodkin_arrow", "bracer", "chemistry"],
        dataset=data,
    )

    assert elite_huskarl.hp == 70
    assert elite_huskarl.main_attack == 16
    assert elite_huskarl.melee_armor == 2
    assert elite_huskarl.pierce_armor == 10
    assert elite_huskarl.armors["infantry"] == 0
    assert elite_huskarl.armors["unique_unit"] == 0
    assert calculate_damage(arbalester, elite_huskarl).damage == 1
    assert calculate_damage(elite_huskarl, arbalester).damage == 26


def test_ghulam_line_loads_and_counters_archers(data):
    elite_ghulam = resolve_unit(
        "ghulam",
        "elite_ghulam",
        ["forging", "iron_casting", "blast_furnace", "scale_mail", "chain_mail"],
        dataset=data,
    )
    arbalester = resolve_unit(
        "archer",
        "arbalester",
        ["fletching", "bodkin_arrow", "bracer", "chemistry"],
        dataset=data,
    )

    assert elite_ghulam.hp == 70
    assert elite_ghulam.main_attack == 15
    assert elite_ghulam.melee_armor == 2
    assert elite_ghulam.pierce_armor == 8
    assert elite_ghulam.armors["infantry"] == 0
    assert elite_ghulam.armors["unique_unit"] == 0
    assert calculate_damage(arbalester, elite_ghulam).damage == 2
    assert calculate_damage(elite_ghulam, arbalester).damage == 21


def test_imperial_camel_rider_loads_with_stable_upgrades(data):
    imperial_camel = resolve_unit(
        "imperial_camel_rider",
        "imperial_camel_rider",
        [
            "forging",
            "iron_casting",
            "blast_furnace",
            "scale_barding",
            "chain_barding",
            "plate_barding",
            "bloodlines",
        ],
        dataset=data,
    )
    paladin = resolve_unit("knight", "paladin", dataset=data)

    assert imperial_camel.hp == 160
    assert imperial_camel.main_attack == 12
    assert imperial_camel.melee_armor == 3
    assert imperial_camel.pierce_armor == 4
    assert imperial_camel.armors["camel"] == 0
    assert calculate_damage(imperial_camel, paladin).damage == 28


def test_resource_loss_tracks_target_cost_split(data):
    knight = resolve_unit("knight", "knight", dataset=data)
    archer = resolve_unit("archer", "archer", dataset=data)

    result = calculate_damage(knight, archer)

    assert result.damage == 10
    assert result.hp_fraction_removed == pytest.approx(1 / 3)
    assert result.resource_loss.food == 0
    assert result.resource_loss.wood == pytest.approx(25 / 3)
    assert result.resource_loss.gold == pytest.approx(15)
    assert result.resource_loss_total == pytest.approx(70 / 3)


def test_siege_and_heavy_siege_are_distinct_classes(data):
    bombard = resolve_unit("bombard_cannon", "bombard_cannon", dataset=data)
    mangonel = resolve_unit("mangonel", "mangonel", dataset=data)

    assert calculate_damage(bombard, mangonel).damage == 60
    assert calculate_damage(mangonel, bombard).damage == 50


def test_rejects_inapplicable_and_duplicate_upgrades(data):
    with pytest.raises(ValueError, match="does not apply"):
        resolve_unit("archer", "archer", ["forging"], dataset=data)
    with pytest.raises(ValueError, match="duplicates"):
        resolve_unit("archer", "archer", ["fletching", "fletching"], dataset=data)


def test_civilization_rosters_filter_unit_lines_and_tiers(data):
    assert data.civilization_ids[0] == "generic"
    assert {"franks", "goths", "hindustanis", "bohemians", "bengalis"} <= set(data.civilization_ids)
    assert "paladin" in data.tier_ids_for("franks", "knight")
    assert "hussar" not in data.tier_ids_for("franks", "scout_cavalry")
    assert data.tier_ids_for("hindustanis", "ghulam") == ("ghulam", "elite_ghulam")
    assert "halberdier" not in data.tier_ids_for("hindustanis", "spearman")
    assert "arbalester" in data.tier_ids_for("generic", "archer")


def test_civilization_techs_filter_available_upgrades(data):
    frank_knight_upgrades = {upgrade.id for upgrade in data.upgrades_for("knight", "franks")}
    hindustani_ghulam_upgrades = {upgrade.id for upgrade in data.upgrades_for("ghulam", "hindustanis")}
    briton_archer_upgrades = {upgrade.id for upgrade in data.upgrades_for("archer", "britons")}

    assert "bloodlines" not in frank_knight_upgrades
    assert {"forging", "iron_casting", "blast_furnace", "plate_barding"} <= frank_knight_upgrades
    assert "plate_mail" not in hindustani_ghulam_upgrades
    assert {"scale_mail", "chain_mail"} <= hindustani_ghulam_upgrades
    assert "bracer" in briton_archer_upgrades
    assert "bloodlines" in {upgrade.id for upgrade in data.upgrades_for("knight", "generic")}


def test_frank_mounted_hp_bonus_applies_without_bloodlines(data):
    paladin = resolve_civilization_unit(
        "franks",
        "knight",
        "paladin",
        ["forging", "iron_casting", "blast_furnace", "scale_barding", "chain_barding", "plate_barding"],
        dataset=data,
    )

    assert paladin.hp == 192
    assert paladin.main_attack == 18
    assert paladin.melee_armor == 5
    assert paladin.pierce_armor == 7
    assert paladin.bonus_ids == ("franks_mounted_hp",)


def test_civilization_resolver_rejects_unavailable_tiers_and_upgrades(data):
    with pytest.raises(ValueError, match="Franks cannot research"):
        resolve_civilization_unit("franks", "knight", "paladin", ["bloodlines"], dataset=data)
    with pytest.raises(ValueError, match="Hindustanis cannot field"):
        resolve_civilization_unit("hindustanis", "spearman", "halberdier", dataset=data)


def test_damage_relevant_civ_bonuses_apply(data):
    hand_cannoneer = resolve_civilization_unit(
        "hindustanis",
        "hand_cannoneer",
        "hand_cannoneer",
        ["padded_archer", "leather_archer", "ring_archer"],
        dataset=data,
    )
    light_cavalry = resolve_civilization_unit("bengalis", "scout_cavalry", "light_cavalry", dataset=data)
    elite_skirmisher = resolve_unit("skirmisher", "elite_skirmisher", dataset=data)
    bohemian_halberdier = resolve_civilization_unit("bohemians", "spearman", "halberdier", dataset=data)
    paladin = resolve_unit("knight", "paladin", dataset=data)

    assert hand_cannoneer.melee_armor == 5
    assert hand_cannoneer.pierce_armor == 5
    assert calculate_damage(light_cavalry, elite_skirmisher).damage == 9
    assert calculate_damage(bohemian_halberdier, paladin).damage == 44


def test_every_configured_pair_calculates(data):
    units = [
        resolve_unit(line.id, tier.id, dataset=data)
        for line in data.lines.values()
        for tier in line.tiers
    ]
    assert len(units) == 58
    for attacker in units:
        for defender in units:
            result = calculate_damage(attacker, defender)
            assert result.damage >= 1
            assert result.hits_to_kill >= 1


def test_duplicate_line_id_fails_validation(tmp_path: Path):
    original = yaml.safe_load(Path("data/aoe2_de_2026-06-30.yaml").read_text(encoding="utf-8"))
    original["unit_lines"].append(original["unit_lines"][0])
    invalid = tmp_path / "invalid.yaml"
    invalid.write_text(yaml.safe_dump(original), encoding="utf-8")

    with pytest.raises(DataValidationError, match="Duplicate unit-line id"):
        load_dataset(invalid)
