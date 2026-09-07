from dataclasses import asdict
import json
from pathlib import Path

from streamlit.testing.v1 import AppTest

from build_planner.models import ARABIA_SCOUT_RUSH_CASTLE_DROP, Assumptions, normalize_rows, opening_plan


APP = Path(__file__).resolve().parents[1] / "build_planner" / "app.py"


def test_planner_renders_timeline_and_assumption_changes_recalculate():
    app = AppTest.from_file(APP, default_timeout=30).run()
    assert not app.exception
    assert app.title[0].value == "AoE2 Build Planner"
    assert [t.label for t in app.tabs] == ["Timeline", "Plan", "Advanced"]
    assert len(app.get("vega_lite_chart")) == 5
    assert any("Villager assignment tuple" in item.value for item in app.markdown)
    assert any("Simple summary" in item.value for item in app.markdown)
    assert app.metric[0].value != "—"
    assert app.metric[1].value != "—"
    food = app.metric[4].value
    next(w for w in app.number_input if w.label == "Sheep collection / second").set_value(.1)
    app.run()
    assert not app.exception
    assert app.metric[4].value != food
    next(w for w in app.slider if w.label == "Inspect game time").set_value(0)
    app.run()
    assert not app.exception
    assert app.metric[4].value == "150"


def test_empty_plan_and_invalid_edit_are_handled():
    app = AppTest.from_file(APP, default_timeout=30).run()
    next(w for w in app.selectbox if w.label == "Starting plan").select("Empty plan")
    next(b for b in app.button if b.label == "Load starting plan").click()
    app.run()
    assert not app.exception
    assert app.metric[0].value == "—"
    assert app.metric[2].value == "4"  # no house is silently built
    version = app.session_state["planner_version"]
    app.session_state[f"planner_{version}_editor"] = {
        "edited_rows": {}, "added_rows": [dict(ID="bad", Trigger="Game time", Value="oops", Action="Assign", Target="Wood", Selection="Specific villagers", Villagers="1", Workers="1", Count=1)], "deleted_rows": []}
    app.run()
    assert not app.exception
    assert "Row 1" in app.error[0].value


def test_pasted_plan_import_replaces_rows_and_settings():
    app = AppTest.from_file(APP, default_timeout=30).run()
    document = {
        "version": 2,
        "rows": normalize_rows(opening_plan()),
        "assumptions": asdict(Assumptions(rates={**Assumptions().rates, "Wood": .44})),
        "minutes": 18,
        "target": 18,
        "auto": True,
    }
    next(w for w in app.text_area if w.label == "Paste plan JSON").set_value(json.dumps(document))
    app.run()
    next(b for b in app.button if b.label == "Import pasted plan").click()
    app.run()
    assert not app.exception
    assert app.metric[2].value == "18"
    assert next(w for w in app.slider if w.label == "End time (game minutes)").value == 18
    assert next(w for w in app.number_input if w.label == "Wood collection / second").value == .44
    assert not app.get("file_uploader")
    assert all(button.label != "Save plan + assumptions" for button in app.get("download_button"))


def test_18_villager_preset_and_trigger_editor():
    app = AppTest.from_file(APP, default_timeout=30).run()
    next(w for w in app.selectbox if w.label == "Starting plan").select("18-villager opening")
    next(b for b in app.button if b.label == "Load starting plan").click()
    app.run()
    assert not app.exception
    assert app.metric[2].value == "18"
    assert app.metric[0].value != "—"
    version = app.session_state["planner_version"]
    # Make Feudal's trigger unreachable within this build. It must no longer
    # research, but the dormant instruction must not stop villager production.
    app.session_state[f"planner_{version}_editor"] = {
        "edited_rows": {11: {"Value": "50"}}, "added_rows": [], "deleted_rows": []}
    app.run()
    assert not app.exception
    assert app.metric[2].value == "18"
    assert app.metric[0].value == "—"


def test_arabia_scout_rush_castle_drop_preset_loads_defaults():
    app = AppTest.from_file(APP, default_timeout=30).run()
    next(w for w in app.selectbox if w.label == "Starting plan").select(ARABIA_SCOUT_RUSH_CASTLE_DROP)
    next(b for b in app.button if b.label == "Load starting plan").click()
    app.run()
    assert not app.exception
    assert next(w for w in app.slider if w.label == "End time (game minutes)").value == 22
    assert next(w for w in app.number_input if w.label == "Stop at villager count").value == 60
    assert app.metric[0].value != "—"


def test_live_legacy_editor_migration_preserves_unsaved_edits():
    app = AppTest.from_file(APP, default_timeout=30)
    app.session_state["planner_version"] = 0
    app.session_state["planner_rows"] = [dict(Time="00:00", Action="Assign", Target="Sheep", Villagers="1-3", Count=1)]
    app.session_state["planner_defaults"] = {}
    app.session_state["planner_schema"] = 1
    app.session_state["planner_0_editor"] = {"edited_rows": {0: {"Target": "Wood"}}, "added_rows": [], "deleted_rows": []}
    app.run()
    assert not app.exception
    assert app.session_state["planner_rows"][0]["Target"] == "Wood"
    assert app.session_state["planner_rows"][0]["Trigger"] == "Game time"
    assert app.session_state["planner_schema"] == 2


def test_insert_between_steps_preserves_live_edits_references_and_settings():
    app = AppTest.from_file(APP, default_timeout=30).run()
    next(w for w in app.selectbox if w.label == "Starting plan").select("18-villager opening")
    next(b for b in app.button if b.label == "Load starting plan").click()
    app.run()
    next(w for w in app.number_input if w.label == "Wood collection / second").set_value(.45)
    next(w for w in app.number_input if w.label == "Stop at villager count").set_value(21)
    next(w for w in app.slider if w.label == "End time (game minutes)").set_value(18)
    version = app.session_state["planner_version"]
    live_edits = {
        "edited_rows": {0: {"Value": "00:03"}},
        "added_rows": [dict(ID="tail", Trigger="Game time", Value="10:00", Action="Assign", Target="Wood",
                            Selection="Specific villagers", Villagers="18", Workers="1", Count=1)],
        "deleted_rows": [],
    }
    app.session_state[f"planner_{version}_editor"] = live_edits
    app.run()
    assert not app.exception
    next(w for w in app.selectbox if w.label == "Insert new row").select_index(8)
    next(b for b in app.button if b.label == "Insert row").click()
    # AppTest doesn't round-trip data_editor changes across runs. Supply the
    # current client patch on the click, as the browser does.
    app.session_state[f"planner_{version}_editor"] = live_edits
    app.run()
    assert not app.exception
    rows = app.session_state["planner_rows"]
    assert rows[0]["Value"] == "00:03"
    assert rows[7]["ID"] == "house-c"
    assert rows[8]["ID"] == "step-1"
    assert rows[9]["ID"] == "mill"
    assert rows[9]["Value"] == "house-c"
    assert rows[-1]["ID"] == "tail"
    assert next(w for w in app.number_input if w.label == "Wood collection / second").value == .45
    assert next(w for w in app.number_input if w.label == "Stop at villager count").value == 21
    assert next(w for w in app.slider if w.label == "End time (game minutes)").value == 18
    # Complete the inserted row using the fresh editor, then edit again.
    revision = app.session_state["planner_editor_revision"]
    app.session_state[f"planner_{version}_editor_{revision}"] = {
        "edited_rows": {8: {"Action": "Build", "Target": "House", "Villagers": "7", "Value": "05:00"}},
        "added_rows": [], "deleted_rows": [],
    }
    app.run()
    assert not app.exception
    assert not app.error


def test_insert_works_in_empty_or_incomplete_plan_and_generates_unique_ids():
    app = AppTest.from_file(APP, default_timeout=30).run()
    next(w for w in app.selectbox if w.label == "Starting plan").select("Empty plan")
    next(b for b in app.button if b.label == "Load starting plan").click()
    app.run()
    next(b for b in app.button if b.label == "Insert row").click()
    app.run()
    assert not app.exception
    assert app.session_state["planner_rows"][0]["ID"] == "step-1"
    # An incomplete row must not prevent inserting another row before it.
    next(b for b in app.button if b.label == "Insert row").click()
    app.run()
    assert not app.exception
    assert [r["ID"] for r in app.session_state["planner_rows"]] == ["step-2", "step-1"]
    next(w for w in app.selectbox if w.label == "Insert new row").select_index(2)
    next(b for b in app.button if b.label == "Insert row").click()
    app.run()
    assert not app.exception
    assert [r["ID"] for r in app.session_state["planner_rows"]] == ["step-2", "step-1", "step-3"]
