from pathlib import Path

import pytest
import yaml

from damage_calculations import (
    AGE_NAMES,
    COMBAT_DATA_FILES,
    DEFAULT_DATA_PATH,
    DataValidationError,
    calculate_damage,
    load_dataset,
    resolve_civilization_unit,
    resolve_unit,
)


def current_combat_raw():
    raw = {"schema_version": 1}
    for key, filename in COMBAT_DATA_FILES.items():
        component = yaml.safe_load((DEFAULT_DATA_PATH / filename).read_text(encoding="utf-8"))
        raw[key] = component[key]
    return raw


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
    assert len(units) == 67
    for attacker in units:
        for defender in units:
            result = calculate_damage(attacker, defender)
            assert result.damage >= 1
            assert result.hits_to_kill >= 1


def test_duplicate_line_id_fails_validation(tmp_path: Path):
    original = current_combat_raw()
    original["unit_lines"].append(original["unit_lines"][0])
    invalid = tmp_path / "invalid.yaml"
    invalid.write_text(yaml.safe_dump(original), encoding="utf-8")

    with pytest.raises(DataValidationError, match="Duplicate unit-line id"):
        load_dataset(invalid)


def test_requested_civilizations_and_technology_restrictions(data):
    for civ in ("vietnamese", "italians", "portuguese"):
        assert data.civilization_ids.count(civ) == 1
    assert data.tier_ids_for("italians", "spearman") == ("spearman", "pikeman")
    assert data.tier_ids_for("portuguese", "scout_cavalry") == ("scout_cavalry", "light_cavalry")
    assert data.tier_ids_for("vietnamese", "fire_lancer") == ("fire_lancer", "elite_fire_lancer")
    assert "gambesons" not in data.civilization("italians").technology_ids
    assert "gambesons" in data.civilization("portuguese").technology_ids
    with pytest.raises(ValueError, match="cannot research"):
        resolve_civilization_unit("italians", "knight", "knight", ["chatras"], dataset=data)
    with pytest.raises(KeyError, match="cannot field"):
        resolve_civilization_unit("portuguese", "genoese_crossbowman", "genoese_crossbowman", dataset=data)


def test_genoese_crossbowman_counters_mounted_units(data):
    genoese = resolve_civilization_unit(
        "italians", "genoese_crossbowman", "elite_genoese_crossbowman",
        ["fletching", "bodkin_arrow", "bracer", "chemistry", "padded_archer", "leather_archer", "ring_archer"],
        dataset=data,
    )
    assert (genoese.hp, genoese.main_attack) == (50, 10)
    assert (genoese.melee_armor, genoese.pierce_armor) == (5, 5)
    knight = resolve_unit("knight", "knight", dataset=data)
    elephant = resolve_unit("battle_elephant", "battle_elephant", dataset=data)
    camel = resolve_unit("camel_rider", "camel_rider", dataset=data)
    assert calculate_damage(genoese, knight).damage == 15
    assert calculate_damage(genoese, elephant).damage == 22
    assert calculate_damage(genoese, camel).damage == 16
    assert resolve_civilization_unit("italians", "skirmisher", "skirmisher", dataset=data).melee_armor == 0
    assert resolve_civilization_unit("italians", "hand_cannoneer", "hand_cannoneer", dataset=data).pierce_armor == 0


def test_condottiero_counters_gunpowder_and_resists_infantry_bonus(data):
    condo = resolve_civilization_unit("italians", "condottiero", "condottiero", dataset=data)
    cannon = resolve_unit("hand_cannoneer", "hand_cannoneer", dataset=data)
    militia = resolve_unit("militia", "militia", dataset=data)
    assert condo.hp == 80
    assert calculate_damage(condo, cannon).damage == 19
    assert calculate_damage(cannon, condo).damage == 16
    # The negative Condottiero class must not reduce hits against other units.
    assert calculate_damage(cannon, militia).damage == 26
    upgraded = resolve_civilization_unit(
        "italians", "condottiero", "condottiero",
        ["forging", "iron_casting", "blast_furnace", "scale_mail", "chain_mail", "plate_mail"], dataset=data,
    )
    assert (upgraded.main_attack, upgraded.melee_armor, upgraded.pierce_armor) == (14, 5, 5)


def test_organ_gun_primary_hit_and_upgrade_access(data):
    organ = resolve_civilization_unit("portuguese", "organ_gun", "elite_organ_gun", dataset=data)
    militia = resolve_unit("militia", "militia", dataset=data)
    condo = resolve_unit("condottiero", "condottiero", dataset=data)
    assert (organ.hp, organ.main_attack, organ.pierce_armor) == (70, 8, 6)
    assert organ.costs.gold == 56
    assert calculate_damage(organ, militia).damage == 9
    assert calculate_damage(organ, condo).damage == 8
    assert calculate_damage(condo, organ).damage == 18
    assert not data.upgrades_for("organ_gun", "portuguese")


def test_vietnamese_chatras_and_fire_lancer_hp(data):
    elephant = resolve_civilization_unit(
        "vietnamese", "battle_elephant", "elite_battle_elephant", ["chatras", "bloodlines"], dataset=data,
    )
    assert elephant.hp == 420
    lancer = resolve_civilization_unit("vietnamese", "fire_lancer", "elite_fire_lancer", dataset=data)
    assert lancer.hp == 102
    assert calculate_damage(lancer, resolve_unit("knight", "knight", dataset=data)).damage == 23
    assert resolve_civilization_unit("vietnamese", "rattan_archer", "rattan_archer", dataset=data).hp == 40
    assert resolve_civilization_unit("vietnamese", "skirmisher", "imperial_skirmisher", dataset=data).hp == 48


def test_caravel_upgrades_and_portuguese_bonuses(data):
    caravel = resolve_civilization_unit("portuguese", "caravel", "caravel", dataset=data)
    elite = resolve_civilization_unit(
        "portuguese", "caravel", "elite_caravel",
        ["fletching", "bodkin_arrow", "bracer", "chemistry", "careening", "dry_dock"], dataset=data,
    )
    assert caravel.hp == pytest.approx(149.5)
    assert (elite.hp, elite.main_attack, elite.pierce_armor) == (180, 11, 8)
    assert elite.costs.wood == 90
    assert elite.costs.gold == pytest.approx(34.4)
    assert calculate_damage(elite, caravel).damage == 12
    assert calculate_damage(resolve_unit("bombard_cannon", "bombard_cannon", dataset=data), caravel).damage == 80


def test_new_civilization_discounts_change_economic_damage(data):
    italian = resolve_civilization_unit("italians", "hand_cannoneer", "hand_cannoneer", dataset=data)
    portuguese = resolve_civilization_unit("portuguese", "knight", "knight", dataset=data)
    generic = resolve_unit("hand_cannoneer", "hand_cannoneer", dataset=data)
    assert (italian.costs.food, italian.costs.gold) == (36, 40)
    assert (portuguese.costs.food, portuguese.costs.gold) == (60, 60)
    assert generic.costs.total == 95
    attacker = resolve_unit("archer", "archer", dataset=data)
    assert calculate_damage(attacker, italian).resource_loss_total == pytest.approx(7.6)


@pytest.mark.parametrize("multipliers", [{"silver": 0.8}, {"gold": -1}, {"gold": float("inf")}, {"gold": "cheap"}])
def test_invalid_cost_multipliers_are_rejected(tmp_path, multipliers):
    original = current_combat_raw()
    original["civilizations"][-1]["bonuses"][0]["modifiers"] = {"cost_multipliers": multipliers}
    path = tmp_path / "invalid.yaml"
    path.write_text(yaml.safe_dump(original))
    with pytest.raises(DataValidationError):
        load_dataset(path)


def test_age_filters_unit_lines_tiers_and_research(data):
    assert AGE_NAMES == ("Dark Age", "Feudal Age", "Castle Age", "Imperial Age")
    assert data.line_ids_for("generic", "Dark Age") == ("villager", "militia", "champi")
    assert data.tier_ids_for("generic", "militia", "Castle Age") == (
        "militia",
        "man_at_arms",
        "long_swordsman",
    )
    assert "champion" not in data.tier_ids_for("generic", "militia", "Castle Age")
    castle_upgrades = {upgrade.id for upgrade in data.upgrades_for("militia", "generic", "Castle Age")}
    assert {"forging", "iron_casting", "scale_mail", "chain_mail", "gambesons"} <= castle_upgrades
    assert {"blast_furnace", "plate_mail"}.isdisjoint(castle_upgrades)
    assert not data.tier_ids_for("italians", "condottiero", "Castle Age")
    assert "condottiero" not in data.line_ids_for("italians", "Castle Age")


def test_combat_yaml_is_split_into_stable_themed_files():
    assert {path.name for path in DEFAULT_DATA_PATH.glob("*.yaml")} == {
        *COMBAT_DATA_FILES.values(),
        "compositions.yaml",
    }


def test_resolvers_reject_units_and_research_from_later_ages(data):
    with pytest.raises(ValueError, match="Champion is not available in Castle Age"):
        resolve_unit("militia", "champion", age="Castle Age", dataset=data)
    with pytest.raises(ValueError, match="Blast Furnace is not available in Castle Age"):
        resolve_unit(
            "militia",
            "long_swordsman",
            ["blast_furnace"],
            age="Castle Age",
            dataset=data,
        )
    with pytest.raises(ValueError, match="Franks cannot field paladin"):
        resolve_civilization_unit("franks", "knight", "paladin", age="Castle Age", dataset=data)
    unit = resolve_civilization_unit(
        "franks",
        "knight",
        "knight",
        ["forging", "iron_casting", "scale_barding", "chain_barding"],
        age="Castle Age",
        dataset=data,
    )
    assert unit.main_attack == 12


def test_invalid_age_in_data_is_rejected(tmp_path):
    original = current_combat_raw()
    original["unit_lines"][0]["tiers"][0]["age"] = "Discovery Age"
    path = tmp_path / "invalid.yaml"
    path.write_text(yaml.safe_dump(original))
    with pytest.raises(DataValidationError, match="age is invalid"):
        load_dataset(path)
