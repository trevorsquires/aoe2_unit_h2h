from pathlib import Path

import pytest
import yaml

from damage_calculations import (
    DataValidationError,
    calculate_damage,
    load_dataset,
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


def test_bonus_upgrade_changes_damage(data):
    cavalry_archer = resolve_unit(
        "cavalry_archer", "cavalry_archer", ["parthian_tactics"], dataset=data
    )
    pikeman = resolve_unit("spearman", "pikeman", dataset=data)

    assert calculate_damage(cavalry_archer, pikeman).damage == 10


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


def test_every_configured_pair_calculates(data):
    units = [
        resolve_unit(line.id, tier.id, dataset=data)
        for line in data.lines.values()
        for tier in line.tiers
    ]
    assert len(units) == 31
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
