from streamlit.testing.v1 import AppTest


def test_app_recalculates_after_unit_tier_and_upgrade_changes():
    app = AppTest.from_file("app.py", default_timeout=20).run()
    assert not app.exception
    assert any("Economic impact per hit" in block.value for block in app.markdown)

    app.selectbox[0].select("spearman").run()
    app.radio[0].set_value("halberdier").run()
    app.checkbox[0].check().run()

    assert not app.exception
    assert app.selectbox[0].value == "spearman"
    assert app.radio[0].value == "halberdier"
    assert app.checkbox[0].value is True
    assert any("37" in block.value and "damage / hit" in block.value for block in app.markdown)
    assert any("resources removed" in block.value for block in app.markdown)
