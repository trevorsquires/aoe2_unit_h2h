from dataclasses import asdict, replace
import json

import pytest

from build_planner.models import (
    Assumptions, JOBS, RESOURCES, Step, arabia_scout_rush_castle_drop_document,
    example_plan, opening_plan, normalize_rows, parse_time, parse_villagers, steps_from_rows,
)
from build_planner.simulation import simulate
from build_planner.summary import summarize_build


def assumptions(**kwargs):
    return replace(Assumptions(), walking_seconds=0, **kwargs)


def test_second_boundaries_and_resource_conservation():
    a = assumptions(starting_houses=2)
    r = simulate([], a, duration=26)
    assert len(r.snapshots) == 27
    assert r.snapshots[0]["Food"] == 150  # first villager paid at 0
    assert r.snapshots[24]["Villagers"] == 3
    assert r.snapshots[25]["Villagers"] == 4
    assert r.snapshots[25]["Food"] == pytest.approx(200 - 100 + 3 * .31 * 25)
    for snapshot in r.snapshots:
        for resource in RESOURCES:
            label = resource.title()
            assert snapshot[label] == pytest.approx(
                a.starting_resources[resource] + snapshot[f"{label} gathered"] - snapshot[f"{label} spent"])
            assert snapshot[label] >= 0


def test_housing_blocks_production_until_building_completes():
    r = simulate([Step(30, "Build", "House", (1,))], assumptions(), duration=81)
    assert r.snapshots[25]["TC"] == "Population cap: need House"
    assert r.snapshots[54]["Capacity"] == 5
    assert r.snapshots[55]["Capacity"] == 10
    assert r.snapshots[79]["Villagers"] == 4
    assert r.snapshots[80]["Villagers"] == 5


def test_terminal_snapshot_retains_idle_reason_without_starting_new_orders():
    r = simulate([], assumptions(), duration=25)
    assert r.snapshots[-1]["TC"] == "Population cap: need House"
    r = simulate([], assumptions(starting_houses=1), duration=25)
    assert r.snapshots[-1]["TC"] == "Ready to train villager"
    assert r.snapshots[-1]["Food spent"] == 50


def test_builders_do_not_gather_and_conflicting_builds_wait():
    r = simulate([Step(0, "Build", "House", (1, 2)), Step(0, "Build", "House", (1,))],
                 assumptions(), duration=50, auto_villagers=False)
    assert r.snapshots[18]["V Building"] == 2
    assert r.snapshots[18]["Food gathered"] == pytest.approx(18 * .31)
    assert r.steps[0]["Completed"] == "00:19"
    assert r.steps[1]["Started"] == "00:19"
    assert r.steps[1]["Wait (s)"] == 19


def test_future_assignment_does_not_create_phantom_workers():
    r = simulate([Step(0, "Assign", "Wood", (4,))], assumptions(), duration=26)
    assert r.snapshots[24]["V Wood"] == 0
    assert r.snapshots[25]["V Wood"] == 1
    assert r.snapshots[26]["Wood"] == pytest.approx(200.35)


def test_research_waits_for_current_villager_then_owns_tc():
    r = simulate([Step(10, "Research", "Loom")], assumptions(starting_houses=2), duration=76)
    assert r.steps[0]["Started"] == "00:25"
    assert r.steps[0]["Completed"] == "00:50"
    assert r.snapshots[49]["Villagers"] == 4
    assert r.snapshots[50]["TC"] == "Villager"
    assert r.snapshots[75]["Villagers"] == 5


def test_food_pool_depletion_is_capped_and_gatherers_idle():
    a = assumptions(supplies={"Sheep": 1., "Hunt": 0., "Berries": 0.})
    r = simulate([], a, duration=10, auto_villagers=False)
    assert r.snapshots[2]["Food"] == pytest.approx(201.)
    assert r.snapshots[2]["V Idle"] == 3
    assert r.snapshots[-1]["Remaining Sheep"] == 0


def test_farms_cost_wood_and_take_time_and_reseed():
    a = assumptions(farm_food=1., farm_wood=60.)
    r = simulate([Step(0, "Assign", "Farm", (1,))], a, duration=36, auto_villagers=False)
    assert r.snapshots[0]["Wood"] == 140
    assert r.snapshots[14]["V Building"] == 1
    assert r.snapshots[15]["V Farm"] == 1
    assert r.snapshots[19]["Wood"] == 80
    assert r.snapshots[19]["V Building"] == 1
    assert r.snapshots[34]["V Farm"] == 1


def test_farm_cannot_be_free_and_reseeding_can_be_disabled():
    a = assumptions(starting_resources=dict(food=200., wood=0., gold=100., stone=200.))
    r = simulate([Step(0, "Assign", "Farm", (1, 2, 3))], a, duration=20, auto_villagers=False)
    assert r.snapshots[-1]["Food"] == pytest.approx(200 + 3 * .31 * 20)
    assert r.snapshots[-1]["V Sheep"] == 3  # keep gathering until plots are affordable
    assert r.snapshots[-1]["Wood spent"] == 0
    a = assumptions(farm_food=1., reseed=False)
    r = simulate([Step(0, "Assign", "Farm", (1,))], a, duration=40, auto_villagers=False)
    assert r.snapshots[-1]["Wood spent"] == 60
    assert r.snapshots[-1]["V Idle"] == 1


def test_farm_preserved_during_temporary_build_assignment():
    r = simulate([Step(0, "Assign", "Farm", (1,)), Step(20, "Build", "House", (1,))],
                 assumptions(), duration=50, auto_villagers=False)
    assert r.snapshots[-1]["Wood spent"] == 85
    assert r.snapshots[45]["V Farm"] == 1


def test_age_requires_two_distinct_completed_buildings():
    a = assumptions(starting_resources=dict(food=2000., wood=2000., gold=1000., stone=200.))
    steps = [Step(0, "Build", "House", (1,)), Step(0, "Build", "Mill", (2,)), Step(0, "Research", "Feudal Age")]
    r = simulate(steps, a, duration=200, auto_villagers=False)
    assert not r.milestones
    assert "two different" in r.steps[-1]["Reason"]
    steps.insert(2, Step(0, "Build", "Lumber Camp", (3,)))
    r = simulate(steps, a, duration=200, auto_villagers=False)
    assert r.milestones["Feudal Age"] == 165


def test_production_batches_and_pop_reservations():
    a = assumptions(starting_houses=2, starting_resources=dict(food=2000., wood=2000., gold=1000., stone=200.))
    steps = [Step(0, "Build", "Barracks", (1,)), Step(0, "Train", "Militia", count=3), Step(0, "Train", "Militia", count=2)]
    r = simulate(steps, a, duration=156, auto_villagers=False)
    assert r.steps[1]["Started"] == "00:50"
    assert r.steps[1]["Completed"] == "01:53"
    assert r.steps[2]["Started"] == "01:53"
    assert r.snapshots[-1]["Units"]["Militia"] == 5


def test_wood_upgrade_effect_starts_at_completion():
    a = assumptions(starting_resources=dict(food=2000., wood=2000., gold=1000., stone=200.))
    steps = [Step(0, "Assign", "Wood", (1, 2, 3)), Step(0, "Build", "Mill", (1,)),
             Step(0, "Build", "Lumber Camp", (2,)), Step(0, "Research", "Feudal Age"),
             Step(0, "Research", "Double-Bit Axe")]
    r = simulate(steps, a, duration=200, auto_villagers=False)
    assert r.steps[-1]["Completed"] == "03:10"
    assert r.snapshots[189]["Wood / min"] == pytest.approx(3 * .35 * 60)
    assert r.snapshots[190]["Wood / min"] == pytest.approx(3 * .35 * 1.2 * 60)


def test_feudal_blacksmith_upgrade_requires_blacksmith_and_researches():
    a = assumptions(starting_resources=dict(food=2000., wood=2000., gold=1000., stone=200.))
    steps = [
        Step(0, "Build", "Mill", (1,), step_id="mill"),
        Step(0, "Build", "Lumber Camp", (2,), step_id="lumber"),
        Step(0, "Research", "Feudal Age", step_id="feudal"),
        Step(0, "Build", "Blacksmith", (3,), trigger="Step completed", value="feudal", step_id="blacksmith"),
        Step(0, "Research", "Forging", trigger="Step completed", value="blacksmith", step_id="forging"),
    ]
    r = simulate(steps, a, duration=260, auto_villagers=False)
    assert r.steps[-1]["Started"] == "03:25"
    assert r.steps[-1]["Completed"] == "04:15"
    assert "Forging" in r.snapshots[-1]["Technologies"]


def test_example_accounting_and_complete_worker_timeline():
    a = Assumptions()
    r = simulate(steps_from_rows(example_plan()), a, duration=1320)
    assert set(r.milestones) == {"Feudal Age", "Castle Age"}
    assert all(s["Status"] == "Complete" for s in r.steps)
    for snapshot in r.snapshots:
        assert sum(snapshot[f"V {job}"] for job in (*JOBS, "Building", "Walking")) == snapshot["Villagers"]
        assert snapshot["Population"] <= snapshot["Capacity"]
        for resource in RESOURCES:
            label = resource.title()
            assert snapshot[label] == pytest.approx(a.starting_resources[resource] + snapshot[f"{label} gathered"] - snapshot[f"{label} spent"], abs=1e-7)
    worker_bars = [b for b in r.timeline if b["Group"] == "Villagers"]
    for lane in {b["Lane"] for b in worker_bars}:
        bars = [b for b in worker_bars if b["Lane"] == lane]
        assert all(left["End"] == right["Start"] for left, right in zip(bars, bars[1:]))
        assert bars[-1]["End"] == 1320
    assert sum(b["End"] - b["Start"] for b in worker_bars) == sum(s["Villagers"] for s in r.snapshots[:-1])


@pytest.mark.parametrize("value", ["1:60", "-1:00", "abc", "1.5"])
def test_invalid_time(value):
    with pytest.raises(ValueError):
        parse_time(value)


@pytest.mark.parametrize("value", ["0", "4-2", "201", "1,a"])
def test_invalid_villagers(value):
    with pytest.raises(ValueError):
        parse_villagers(value)


def test_invalid_plans_and_assumptions_fail_clearly():
    with pytest.raises(ValueError, match="Row 1"):
        steps_from_rows([dict(Time="00:00", Action="Build", Target="Loom", Villagers="1")])
    with pytest.raises(ValueError, match="only be researched once"):
        simulate([Step(0, "Research", "Loom"), Step(30, "Research", "Loom")])
    with pytest.raises(ValueError, match="nonnegative"):
        simulate([], assumptions(rates={**Assumptions().rates, "Farm": float("nan")}))


def test_saved_plan_round_trip_preserves_simulation_and_unused_cells():
    rows = [{"Time": "0:00", "Action": "Assign", "Target": "Wood", "Villagers": "1-3", "Count": None}]
    a = assumptions(rates={**Assumptions().rates, "Wood": .27})
    before = simulate(steps_from_rows(rows), a, duration=60)
    saved = json.loads(json.dumps({"rows": normalize_rows(rows), "assumptions": asdict(a)}))
    after = simulate(steps_from_rows(saved["rows"]), Assumptions(**saved["assumptions"]), duration=60)
    assert before == after
    assert saved["rows"][0]["Count"] == 1


def test_villager_trigger_leaves_tc_running_until_target_exists():
    a = assumptions(starting_houses=3, starting_resources=dict(food=10000., wood=2000., gold=100., stone=200.))
    steps = [Step(0, "Build", "Mill", (1,)), Step(0, "Build", "Lumber Camp", (2,)),
             Step(0, "Research", "Feudal Age", trigger="Villager count", value="18")]
    r = simulate(steps, a, duration=510, villager_target=18)
    assert r.snapshots[25]["Villagers"] == 4
    assert r.snapshots[374]["Villagers"] == 17
    assert r.steps[-1]["Triggered"] == "06:15"
    assert r.steps[-1]["Started"] == "06:15"
    assert r.steps[-1]["Wait (s)"] == 0
    assert r.milestones["Feudal Age"] == 505
    bars = [b for b in r.timeline if b["Lane"] == "03 · Feudal Age"]
    assert bars[0]["Category"] == "Awaiting trigger"
    assert bars[0]["End"] == 375


def test_missing_age_prerequisites_do_not_deadlock_future_builders():
    a = assumptions(starting_houses=3, starting_resources=dict(food=10000., wood=2000., gold=100., stone=200.))
    steps = [Step(0, "Research", "Feudal Age"), Step(0, "Build", "Mill", (7,)), Step(0, "Build", "Lumber Camp", (12,))]
    r = simulate(steps, a, duration=500)
    assert r.snapshots[25]["Villagers"] == 4
    assert "Feudal Age" in r.milestones


def test_user_opening_uses_birth_and_depletion_events():
    r = simulate(steps_from_rows(opening_plan()), duration=1200, villager_target=18)
    assert r.snapshots[-1]["Villagers"] == 18
    assert "Feudal Age" in r.milestones
    states = {s["ID"]: s for s in r.steps}
    born9 = next(s["Second"] for s in r.snapshots if s["Villagers"] == 9)
    assert states["switch-hunt"]["Triggered"] == f"{born9 // 60:02d}:{born9 % 60:02d}"
    assert r.snapshots[born9 - 1]["V Sheep"] > 0
    assert states["feudal"]["Triggered"] != "00:00"
    assert states["mill"]["Triggered"] == states["house-c"]["Completed"]
    assert states["hunt-finished"]["Status"] == "Complete"


def test_arabia_scout_rush_castle_drop_preset_is_valid():
    document = arabia_scout_rush_castle_drop_document()
    steps = steps_from_rows(document["rows"])
    result = simulate(
        steps,
        Assumptions(**document["assumptions"]),
        duration=document["minutes"] * 60,
        villager_target=document["target"],
        auto_villagers=document["auto"],
    )
    assert document["target"] == 60
    assert any(step.target == "Castle Age" for step in steps)
    assert "Feudal Age" in result.milestones


def test_resource_farm_shortcut_uses_assumptions_and_runs_once():
    a = assumptions(farm_wood=75., starting_resources=dict(food=200., wood=60., gold=100., stone=200.),
                    rates={**Assumptions().rates, "Wood": 1.})
    steps = [Step(0, "Assign", "Wood", (1, 2, 3)),
             Step(0, "Assign", "Farm", trigger="Resource available", value="Can afford a farm", source_job="Wood")]
    r = simulate(steps, a, duration=60, auto_villagers=False)
    assert r.steps[-1]["Triggered"] == "00:05"
    assert r.steps[-1]["Started"] == "00:05"
    assert r.steps[-1]["Selected villagers"] == "1"
    assert r.snapshots[4]["V Wood"] == 3
    assert r.snapshots[5]["V Wood"] == 2
    assert r.snapshots[5]["Wood"] == 0
    assert r.snapshots[-1]["Wood spent"] == 75
    assert len([e for e in r.events if "farm planted" in e["Event"]]) == 1


def test_higher_priority_purchase_can_delay_farm_resource_trigger():
    a = assumptions(starting_resources=dict(food=200., wood=60., gold=100., stone=200.))
    farm = Step(0, "Assign", "Farm", (2,), trigger="Resource available", value="60 Wood")
    r = simulate([Step(0, "Build", "House", (1,)), farm], a, duration=20, auto_villagers=False)
    assert r.steps[1]["Status"] == "Awaiting trigger"
    assert r.snapshots[-1]["Wood"] == 35
    r = simulate([farm, Step(0, "Build", "House", (1,))], a, duration=20, auto_villagers=False)
    assert r.steps[0]["Status"] == "Complete"
    assert r.steps[1]["Status"] == "Waiting"
    assert r.snapshots[-1]["Wood spent"] == 60


def test_bulk_farm_transition_keeps_workers_gathering_until_all_plots_affordable():
    a = assumptions(starting_resources=dict(food=200., wood=119., gold=100., stone=200.),
                    rates={**Assumptions().rates, "Wood": 1.})
    r = simulate([Step(0, "Assign", "Wood", (1, 2)),
                  Step(0, "Assign", "Farm", source_job="Wood", selection_count=2)], a, duration=2, auto_villagers=False)
    assert r.snapshots[0]["V Wood"] == 2
    assert r.snapshots[0]["Wood spent"] == 0
    assert r.steps[-1]["Started"] == "00:01"
    assert r.snapshots[1]["Wood spent"] == 120
    assert r.snapshots[1]["V Building"] == 2


def test_simple_summary_collapses_adjacent_farm_transitions():
    a = assumptions(starting_resources=dict(food=200., wood=180., gold=100., stone=200.))
    steps = [
        Step(0, "Assign", "Wood", (1, 2, 3), step_id="wood"),
        Step(0, "Assign", "Farm", source_job="Wood", step_id="farm"),
        Step(0, "Assign", "Farm", source_job="Wood", trigger="Step completed", value="farm", step_id="farm-2"),
        Step(0, "Assign", "Farm", source_job="Wood", trigger="Step completed", value="farm-2", step_id="farm-3"),
    ]
    result = simulate(steps, a, duration=20, auto_villagers=False)
    summary = summarize_build(steps, result.steps)
    assert "Rows" not in summary[1]
    assert summary[1]["Summary"] == "Move 3 villagers from Wood to farms"
    assert summary[1]["Details"] == "3 villagers assigned across 3 farm steps"


def test_simple_summary_counts_bulk_farm_workers_not_rows():
    a = assumptions(starting_resources=dict(food=200., wood=360., gold=100., stone=200.))
    steps = [
        Step(0, "Assign", "Wood", (1, 2, 3, 4, 5, 6), step_id="wood"),
        Step(0, "Assign", "Farm", source_job="Wood", selection_count=3, step_id="farms"),
    ]
    result = simulate(steps, a, duration=20, auto_villagers=False)
    summary = summarize_build(steps, result.steps)
    assert summary[1]["Summary"] == "Move 3 villagers from Wood to farms"
    assert summary[1]["Details"] == "3 villagers assigned across 1 farm step"


def test_simple_summary_distinguishes_next_villagers_from_reassignments():
    steps = [
        Step(0, "Assign", "Gold", (4, 5, 6), step_id="gold"),
        Step(0, "Assign", "Wood", source_job="Gold", selection_count=2, trigger="Step completed", value="gold", step_id="wood"),
        Step(0, "Assign", "Berries", (4,), trigger="Step completed", value="wood", step_id="berries"),
    ]
    result = simulate(steps, assumptions(starting_houses=2), duration=80)
    summary = summarize_build(steps, result.steps)
    assert summary[0]["Summary"] == "Next 3 villagers go to Gold"
    assert summary[1]["Summary"] == "Move 2 villagers from Gold to Wood"
    assert summary[2]["Summary"] == "Assign 1 villager to Berries"


def test_food_depletion_moves_all_remaining_gatherers_at_next_boundary():
    a = assumptions(supplies=dict(Sheep=1., Hunt=0., Berries=0.))
    r = simulate([Step(0, "Assign", "Wood", trigger="Food depleted", value="Sheep", source_job="Sheep", selection_count=None)],
                 a, duration=5, auto_villagers=False)
    assert r.steps[0]["Triggered"] == "00:02"
    assert r.steps[0]["Selected villagers"] == "1, 2, 3"
    assert r.snapshots[2]["V Wood"] == 3
    assert r.snapshots[2]["Food"] == pytest.approx(201)
    assert r.snapshots[3]["Wood"] == pytest.approx(201.05)


def test_job_selection_excludes_busy_workers_and_does_not_interrupt_building():
    r = simulate([Step(0, "Assign", "Wood", (1, 2, 3)), Step(0, "Build", "House", (1,)),
                  Step(0, "Assign", "Gold", source_job="Wood", selection_count=None)],
                 assumptions(), duration=30, auto_villagers=False)
    assert r.steps[-1]["Selected villagers"] == "2, 3"
    assert r.snapshots[25]["V Wood"] == 1
    assert r.snapshots[25]["V Gold"] == 2
    assert r.steps[1]["Completed"] == "00:25"


def test_step_completion_uses_stable_id_after_reordering():
    steps = [Step(0, "Build", "Mill", (1,), trigger="Step completed", value="house", step_id="mill"),
             Step(0, "Build", "House", (1,), step_id="house")]
    r = simulate(steps, assumptions(), duration=61, auto_villagers=False)
    assert r.steps[0]["Triggered"] == "00:25"
    assert r.steps[0]["Started"] == "00:25"
    assert r.steps[0]["Completed"] == "01:00"


@pytest.mark.parametrize("steps, message", [
    ([Step(0, "Research", "Loom", trigger="Step completed", value="missing")], "Unknown step ID"),
    ([Step(0, "Research", "Loom", trigger="Step completed", value="s1")], "cycle"),
    ([Step(0, "Assign", "Wood", (1,), trigger="Step completed", value="s2"),
      Step(0, "Assign", "Gold", (2,), trigger="Step completed", value="s1")], "cycle"),
    ([Step(0, "Assign", "Wood", (1,), step_id="same"), Step(0, "Assign", "Gold", (2,), step_id="same")], "Duplicate"),
    ([Step(0, "Assign", "Wood", (1,), trigger="Resource available", value="nan Wood")], "Resource value"),
    ([Step(0, "Assign", "Wood", (1,), trigger="Villager count", value="0")], "Villager count"),
])
def test_invalid_triggers_and_references_are_rejected(steps, message):
    with pytest.raises(ValueError, match=message):
        simulate(steps)


def test_trigger_plan_save_roundtrip_and_reference_survives_reorder():
    rows = normalize_rows(opening_plan())
    saved = json.loads(json.dumps(rows))
    assert steps_from_rows(saved) == steps_from_rows(opening_plan())
    # Move a building definition without changing its explicit reference.
    house = saved.pop(7)
    saved.insert(0, house)
    result = simulate(steps_from_rows(saved), duration=1200, villager_target=18)
    states = {s["ID"]: s for s in result.steps}
    assert states["mill"]["Triggered"] == states["house-c"]["Completed"]
