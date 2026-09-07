from pathlib import Path

from streamlit.testing.v1 import AppTest


def test_matchup_app_loads_manual_matchup_tab():
    app = AppTest.from_file(
        Path(__file__).resolve().parents[1] / "matchup_app.py", default_timeout=20
    ).run()

    assert not app.exception
    assert app.title[0].value == "AoE2 Matchup Lab"
    assert any("Choose units and targets" in block.value for block in app.info)
