from streamlit.testing.v1 import AppTest


def test_app_recalculates_after_unit_tier_and_upgrade_changes():
    app = AppTest.from_file("app.py", default_timeout=20).run()
    assert not app.exception
    assert any("Economic impact per hit" in block.value for block in app.markdown)

    app.selectbox[1].select("spearman").run()
    app.selectbox[3].select("knight").run()
    app.radio[0].set_value("halberdier").run()
    app.checkbox[0].check().run()

    assert not app.exception
    assert app.selectbox[0].value == "generic"
    assert app.selectbox[1].value == "spearman"
    assert app.selectbox[2].value == "generic"
    assert app.selectbox[3].value == "knight"
    assert app.radio[0].value == "halberdier"
    assert app.checkbox[0].value is True
    assert any("37" in block.value and "damage / hit" in block.value for block in app.markdown)
    assert any("resources removed" in block.value for block in app.markdown)


def test_app_filters_units_for_selected_civilization():
    app = AppTest.from_file("app.py", default_timeout=20).run()
    assert not app.exception

    app.selectbox[0].select("hindustanis").run()

    assert not app.exception
    assert app.selectbox[0].value == "hindustanis"
    assert any("Ghulam" in option for option in app.selectbox[1].options)
    assert not any("Knight" in option for option in app.selectbox[1].options)
