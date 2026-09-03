import pytest

from composition_data import load_composition_dataset
from deterministic_simulation import simulate_composition_battle
from group_combat import EngagementParameters


@pytest.fixture(scope="module")
def data():
    return load_composition_dataset()


def test_single_target_battle_has_opening_delay_before_paladins_contribute(data):
    result = simulate_composition_battle(
        "franks",
        {"paladin": 4},
        "vietnamese",
        {"arbalester": 8},
        composition_data=data,
    )

    assert result.outcome == "side_a"
    assert result.winner == "side_a"
    assert len(result.periods) == 3
    opening = result.periods[0]
    archer_window = result.periods[1]
    closing = result.periods[2]
    assert opening.side_a_start_counts == {"paladin": 4}
    assert opening.side_b_start_counts == {"arbalester": 8}
    assert opening.started_groups == ()
    assert opening.assignments_from_a == ()
    assert opening.eliminated_groups == ()
    assert opening.duration == pytest.approx((40 - 8) / (1.485 + 0.96))
    assert archer_window.started_groups == ("side_b:arbalester",)
    assert archer_window.assignments_from_a == ()
    assert closing.started_groups == ("side_a:paladin",)
    assert closing.eliminated_groups == ("side_b:arbalester",)
    assert result.side_a_remaining[0].unit_profile_id == "paladin"
    assert result.side_a_remaining[0].count == pytest.approx(2.8334467221)
    assert result.side_b_remaining == ()


def test_mixed_composition_recalculates_after_each_elimination(data):
    result = simulate_composition_battle(
        "franks",
        {"paladin": 4, "elite_throwing_axeman": 3},
        "vietnamese",
        {"arbalester": 8, "halberdier": 6},
        composition_data=data,
    )

    assert len(result.periods) > 1
    assert result.periods[0].side_a_start_counts == {
        "paladin": 4,
        "elite_throwing_axeman": 3,
    }
    assert result.periods[0].side_b_start_counts == {
        "arbalester": 8,
        "halberdier": 6,
    }
    assert result.periods[0].started_groups == ()
    assert result.periods[1].started_groups == ("side_b:halberdier",)
    assert result.periods[2].started_groups == ("side_a:paladin",)
    assert result.periods[3].started_groups == ("side_b:arbalester",)
    assert result.periods[4].started_groups == ("side_a:elite_throwing_axeman",)
    assert result.periods[1].start_time == pytest.approx(result.periods[0].end_time)
    assert result.outcome in {"side_a", "side_b", "draw"}


def test_period_assignments_are_directional(data):
    result = simulate_composition_battle(
        "franks",
        {"paladin": 4, "elite_throwing_axeman": 3},
        "vietnamese",
        {"arbalester": 8, "halberdier": 6},
        composition_data=data,
        max_periods=1,
    )
    period = result.periods[0]

    assert period.assignments_from_a == ()
    assert {
        assignment.attacker.unit_profile_id: assignment.target.unit_profile_id
        for assignment in period.assignments_from_a
    } == {}
    assert {
        assignment.attacker.unit_profile_id: assignment.target.unit_profile_id
        for assignment in period.assignments_from_b
    } == {}


def test_opening_movement_makes_opposing_melee_start_together(data):
    result = simulate_composition_battle(
        "franks",
        {"paladin": 4, "elite_throwing_axeman": 3},
        "vietnamese",
        {"halberdier": 6, "elite_battle_elephant": 2},
        composition_data=data,
        max_periods=4,
    )

    assert result.periods[0].started_groups == ()
    assert result.periods[1].started_groups == ("side_a:paladin", "side_b:halberdier")
    assert result.periods[2].started_groups == ("side_a:elite_throwing_axeman",)
    assert result.periods[3].started_groups == ("side_b:elite_battle_elephant",)


def test_target_overrides_replace_recommended_assignment(data):
    result = simulate_composition_battle(
        "franks",
        {"paladin": 4},
        "vietnamese",
        {"arbalester": 8, "halberdier": 6},
        composition_data=data,
        target_overrides={"side_a": {"paladin": "arbalester"}},
        max_periods=4,
    )

    assert result.periods[3].assignments_from_a[0].target.unit_profile_id == "arbalester"


def test_max_periods_can_stop_before_resolution(data):
    result = simulate_composition_battle(
        "franks",
        {"paladin": 4, "elite_throwing_axeman": 3},
        "vietnamese",
        {"arbalester": 8, "halberdier": 6},
        composition_data=data,
        max_periods=1,
    )

    assert result.outcome == "max_periods"
    assert len(result.periods) == 1
    assert result.side_a_remaining
    assert result.side_b_remaining


def test_closing_speed_parameter_changes_opening_delay(data):
    result = simulate_composition_battle(
        "franks",
        {"paladin": 4},
        "vietnamese",
        {"arbalester": 8},
        EngagementParameters(closing_speed_multiplier=2),
        composition_data=data,
    )

    assert result.outcome == "side_a"
    assert result.periods[0].duration == pytest.approx((40 - 8) / ((1.485 + 0.96) * 2))


def test_rejects_invalid_loop_controls(data):
    with pytest.raises(ValueError, match="max_periods"):
        simulate_composition_battle("franks", {"paladin": 1}, "vietnamese", {"arbalester": 1}, max_periods=0)
    with pytest.raises(ValueError, match="epsilon"):
        simulate_composition_battle("franks", {"paladin": 1}, "vietnamese", {"arbalester": 1}, epsilon=-1)
