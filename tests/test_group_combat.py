from math import inf

import pytest

from composition_data import load_composition_dataset, resolve_civilization_unit
from group_combat import (
    EngagementParameters,
    calculate_unit_group_damage,
    opening_engagement_delay,
)


@pytest.fixture(scope="module")
def data():
    return load_composition_dataset()


@pytest.fixture(scope="module")
def frank_paladin(data):
    return resolve_civilization_unit("franks", "paladin", composition_data=data)


@pytest.fixture(scope="module")
def vietnamese_arbalester(data):
    return resolve_civilization_unit("vietnamese", "arbalester", composition_data=data)


def test_opening_delay_rewards_longer_range_and_penalizes_closing_distance(
    frank_paladin, vietnamese_arbalester
):
    arbalest_delay = opening_engagement_delay(vietnamese_arbalester, frank_paladin)
    paladin_delay = opening_engagement_delay(frank_paladin, vietnamese_arbalester)

    assert arbalest_delay == 0
    assert paladin_delay == pytest.approx(8 / 1.485)


def test_group_damage_reports_raw_and_effective_dps(frank_paladin, vietnamese_arbalester):
    result = calculate_unit_group_damage(
        vietnamese_arbalester,
        10,
        frank_paladin,
        5,
    )

    assert result.damage_per_hit == 3
    assert result.hits_per_second == 5
    assert result.raw_damage_per_second == 15
    assert result.engagement_modifier == 1
    assert result.time_until_contributing == 0
    assert result.effective_damage_per_second == 15
    assert result.defender_total_hp == 960
    assert result.time_to_eliminate == pytest.approx(64)


def test_group_damage_uses_static_starting_count_for_entire_period(
    frank_paladin, vietnamese_arbalester
):
    result = calculate_unit_group_damage(
        frank_paladin,
        5,
        vietnamese_arbalester,
        10,
    )

    assert result.damage_per_hit == 15
    assert result.hits_per_second == pytest.approx(5 / 1.9)
    assert result.raw_damage_per_second == pytest.approx(39.4736842105)
    assert result.engagement_modifier == 1
    assert result.time_until_contributing == pytest.approx(8 / 1.485)
    assert result.effective_damage_per_second == pytest.approx(39.4736842105)
    assert result.defender_total_hp == 480
    assert result.time_to_eliminate == pytest.approx(12.16)


def test_closing_speed_parameter_changes_opening_delay(
    frank_paladin, vietnamese_arbalester
):
    result = calculate_unit_group_damage(
        frank_paladin,
        5,
        vietnamese_arbalester,
        10,
        EngagementParameters(closing_speed_multiplier=2),
    )

    assert result.time_until_contributing == pytest.approx(8 / (1.485 * 2))
    assert result.effective_damage_per_second == result.raw_damage_per_second


def test_resource_dps_uses_raw_dps_after_contribution(frank_paladin, vietnamese_arbalester):
    result = calculate_unit_group_damage(
        frank_paladin,
        5,
        vietnamese_arbalester,
        10,
    )

    assert result.raw_resource_damage_per_second.total == pytest.approx(57.5657894737)
    assert result.effective_resource_damage_per_second.total == pytest.approx(57.5657894737)


def test_zero_attackers_never_eliminate_positive_defender_group(
    frank_paladin, vietnamese_arbalester
):
    result = calculate_unit_group_damage(
        vietnamese_arbalester,
        0,
        frank_paladin,
        5,
    )

    assert result.effective_damage_per_second == 0
    assert result.time_to_eliminate == inf


def test_zero_defenders_are_already_eliminated(frank_paladin, vietnamese_arbalester):
    result = calculate_unit_group_damage(
        vietnamese_arbalester,
        10,
        frank_paladin,
        0,
    )

    assert result.defender_total_hp == 0
    assert result.time_to_eliminate == 0


def test_rejects_negative_counts(frank_paladin, vietnamese_arbalester):
    with pytest.raises(ValueError, match="attacker_count"):
        calculate_unit_group_damage(vietnamese_arbalester, -1, frank_paladin, 5)
    with pytest.raises(ValueError, match="defender_count"):
        calculate_unit_group_damage(vietnamese_arbalester, 10, frank_paladin, -1)
