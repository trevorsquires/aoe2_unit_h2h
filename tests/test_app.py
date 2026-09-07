from pathlib import Path

from streamlit.testing.v1 import AppTest

APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


def test_app_recalculates_after_unit_tier_and_upgrade_changes():
    app = AppTest.from_file(APP_PATH, default_timeout=20).run()
    assert not app.exception
    assert any("Economic impact per hit" in block.value for block in app.markdown)

    app.selectbox(key="left_line").select("spearman").run()
    app.selectbox(key="right_line").select("knight").run()
    app.radio[0].set_value("halberdier").run()
    app.checkbox[0].check().run()

    assert not app.exception
    assert app.selectbox[0].value == "generic"
    assert app.selectbox(key="left_age").value == "Imperial Age"
    assert app.selectbox(key="left_line").value == "spearman"
    assert app.selectbox(key="right_civilization").value == "generic"
    assert app.selectbox(key="right_age").value == "Imperial Age"
    assert app.selectbox(key="right_line").value == "knight"
    assert app.radio[0].value == "halberdier"
    assert app.checkbox[0].value is True
    assert any("37" in block.value and "damage / hit" in block.value for block in app.markdown)
    assert any("resources removed" in block.value for block in app.markdown)


def test_app_filters_units_for_selected_civilization():
    app = AppTest.from_file(APP_PATH, default_timeout=20).run()
    assert not app.exception

    app.selectbox(key="left_civilization").select("hindustanis").run()

    assert not app.exception
    assert app.selectbox(key="left_civilization").value == "hindustanis"
    assert any("Ghulam" in option for option in app.selectbox(key="left_line").options)
    assert not any("Knight" in option for option in app.selectbox(key="left_line").options)


def test_new_civilizations_counter_matchup_and_research_switching():
    app = AppTest.from_file(APP_PATH, default_timeout=20).run()
    app.selectbox(key="left_civilization").select("italians").run()
    app.selectbox(key="left_line").select("genoese_crossbowman").run()
    app.selectbox(key="right_line").select("knight").run()
    assert not app.exception
    assert any("10" in block.value and "damage / hit" in block.value for block in app.markdown)
    app.checkbox(key="left_italians_Imperial Age_genoese_crossbowman_fletching").check().run()
    assert any("11" in block.value and "damage / hit" in block.value for block in app.markdown)

    app.selectbox(key="left_civilization").select("portuguese").run()
    app.selectbox(key="left_line").select("organ_gun").run()
    assert not app.exception
    assert any("No result-affecting research" in block.value for block in app.caption)
    app.selectbox(key="left_line").select("caravel").run()
    app.checkbox(key="left_portuguese_Imperial Age_caravel_careening").check().run()
    assert not app.exception

    app.selectbox(key="left_civilization").select("vietnamese").run()
    app.selectbox(key="left_line").select("battle_elephant").run()
    app.checkbox(key="left_vietnamese_Imperial Age_battle_elephant_chatras").check().run()
    assert not app.exception
    assert any("400 HP" in block.value for block in app.markdown)


def test_age_selector_filters_tiers_and_research():
    app = AppTest.from_file(APP_PATH, default_timeout=20).run()
    app.selectbox(key="left_age").select("Castle Age").run()
    app.selectbox(key="left_line").select("militia").run()

    tier_control = app.radio(key="left_generic_Castle Age_militia_tier")
    assert tier_control.value == "long_swordsman"
    assert tier_control.options == ["Militia", "Man-at-Arms", "Long Swordsman"]
    assert app.checkbox(key="left_generic_Castle Age_militia_iron_casting")
    assert app.checkbox(key="left_generic_Castle Age_militia_chain_mail")
    assert not any(item.label == "Blast Furnace" for item in app.checkbox)
    assert not any(item.label == "Plate Mail Armor" for item in app.checkbox)

    app.selectbox(key="left_line").select("scout_cavalry").run()
    assert app.radio(key="left_generic_Castle Age_scout_cavalry_tier").value == "light_cavalry"
    app.selectbox(key="left_age").select("Imperial Age").run()
    assert app.radio(key="left_generic_Imperial Age_scout_cavalry_tier").value == "hussar"
