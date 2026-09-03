import pytest

from composition_data import load_composition_dataset
from composition_matchups import assign_targets, resolve_composition
from opening_movement import calculate_opening_attack_times


@pytest.fixture(scope="module")
def data():
    return load_composition_dataset()


def test_opposing_melee_targets_start_attacking_together(data):
    side_a = resolve_composition("franks", {"paladin": 4}, composition_data=data)
    side_b = resolve_composition("vietnamese", {"halberdier": 6}, composition_data=data)
    result = calculate_opening_attack_times(
        side_a,
        side_b,
        assign_targets(side_a, side_b),
        assign_targets(side_b, side_a),
    )

    expected = 40 / (side_a[0].unit.speed + side_b[0].unit.speed)
    assert result.start_times[("side_a", "paladin")] == pytest.approx(expected)
    assert result.start_times[("side_b", "halberdier")] == pytest.approx(expected)


def test_ranged_unit_starts_when_target_moves_into_range(data):
    side_a = resolve_composition("franks", {"elite_throwing_axeman": 3}, composition_data=data)
    side_b = resolve_composition("vietnamese", {"halberdier": 6}, composition_data=data)
    result = calculate_opening_attack_times(
        side_a,
        side_b,
        assign_targets(side_a, side_b),
        assign_targets(side_b, side_a),
    )

    expected_axeman = (40 - side_a[0].unit.range) / (
        side_a[0].unit.speed + side_b[0].unit.speed
    )
    expected_halberdier = expected_axeman + side_a[0].unit.range / side_b[0].unit.speed
    assert result.start_times[("side_a", "elite_throwing_axeman")] == pytest.approx(expected_axeman)
    assert result.start_times[("side_b", "halberdier")] == pytest.approx(expected_halberdier)
