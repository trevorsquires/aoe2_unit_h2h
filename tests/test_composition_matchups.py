import pytest

from composition_data import load_composition_dataset
from composition_matchups import (
    assign_composition_targets,
    choose_best_target,
    resolve_composition,
)


@pytest.fixture(scope="module")
def data():
    return load_composition_dataset()


def test_resolve_composition_builds_civ_specific_unit_groups(data):
    groups = resolve_composition(
        "franks",
        {"paladin": 4, "elite_throwing_axeman": 3},
        composition_data=data,
    )

    assert [group.unit_profile_id for group in groups] == ["paladin", "elite_throwing_axeman"]
    assert [group.count for group in groups] == [4, 3]
    assert groups[0].unit.hp == pytest.approx(192)
    assert groups[1].unit.range == 6


def test_static_assignment_is_directional_and_resource_dps_based(data):
    matchup = assign_composition_targets(
        "franks",
        {"paladin": 4, "elite_throwing_axeman": 3},
        "vietnamese",
        {"arbalester": 8, "halberdier": 6},
        composition_data=data,
    )

    frank_targets = {
        assignment.attacker.unit_profile_id: assignment.target.unit_profile_id
        for assignment in matchup.assignments_from_a
    }
    vietnamese_targets = {
        assignment.attacker.unit_profile_id: assignment.target.unit_profile_id
        for assignment in matchup.assignments_from_b
    }

    assert frank_targets == {
        "paladin": "arbalester",
        "elite_throwing_axeman": "arbalester",
    }
    assert vietnamese_targets == {
        "arbalester": "elite_throwing_axeman",
        "halberdier": "paladin",
    }


def test_assignment_keeps_full_phase_one_damage_result(data):
    matchup = assign_composition_targets(
        "franks",
        {"paladin": 4},
        "vietnamese",
        {"arbalester": 8, "halberdier": 6},
        composition_data=data,
    )
    assignment = matchup.assignments_from_a[0]

    assert assignment.attacker.unit_profile_id == "paladin"
    assert assignment.target.unit_profile_id == "arbalester"
    assert assignment.result.attacker_count == 4
    assert assignment.result.defender_count == 8
    assert assignment.score == assignment.result.effective_resource_damage_per_second.total
    assert assignment.score > 0


def test_choose_best_target_prefers_resource_dps_over_faster_elimination(data):
    attackers = resolve_composition("franks", {"hand_cannoneer": 1}, composition_data=data)
    defenders = resolve_composition(
        "vietnamese",
        {"champion": 1, "halberdier": 1},
        composition_data=data,
    )

    assignment = choose_best_target(attackers[0], defenders)

    assert assignment.target.unit_profile_id == "champion"


def test_rejects_invalid_composition_counts(data):
    with pytest.raises(ValueError, match="unit_counts cannot be empty"):
        resolve_composition("franks", {}, composition_data=data)
    with pytest.raises(ValueError, match="greater than zero"):
        resolve_composition("franks", {"paladin": 0}, composition_data=data)
    with pytest.raises(ValueError, match="greater than zero"):
        resolve_composition("franks", {"paladin": -1}, composition_data=data)


def test_rejects_unavailable_composition_unit(data):
    with pytest.raises(ValueError, match="Franks cannot field arbalester"):
        resolve_composition("franks", {"arbalester": 4})
