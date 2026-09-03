# AoE2 Damage Lab

A local Streamlit application for comparing one successful primary hit between civilization-specific units in Age of Empires II: Definitive Edition.

## Run locally

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[test]"
.venv\Scripts\python -m streamlit run app.py
```

Run the deterministic matchup lab with:

```powershell
.venv\Scripts\python -m streamlit run matchup_app.py
```

Run the tests with:

```powershell
.venv\Scripts\python -m pytest
```

## What is modeled

- Generic Barracks, Archery Range, Stable, and common Siege Workshop lines.
- Civilization-specific unit tiers and result-affecting research for the civs configured in the damage dataset, plus a Generic Civ option with every configured unit and upgrade.
- Base melee/pierce damage, hidden bonus attack and armor classes, HP, and configured passive civ bonuses that affect primary-hit damage.
- Damage in both directions and primary hits required to reduce the target below 1 HP.

The MVP assumes a successful primary hit at equal elevation. It does not model accuracy, missed-projectile damage, extra projectiles, splash/tapering, attack speed, range, charged attacks, garrison effects, or research costs.

## Data maintenance

Combat data is frozen in [`data/aoe2_de_2026-06-30.yaml`](data/aoe2_de_2026-06-30.yaml). Unit combat stats are stored locally. Civilization tech-tree availability and configured civ bonuses should be sourced from [aoe2techtree.net](https://aoe2techtree.net/); the app never scrapes at runtime.

To generate a YAML starting point for another civ from the aoe2techtree JSON export:

```powershell
.venv\Scripts\python scripts\extract_techtree_subset.py --civs Armenians
```

Use `--data-json` and `--strings-json` to point at cached copies of the upstream JSON files when working offline.

When updating balance data:

1. Copy the YAML to a newly dated filename and update `DEFAULT_DATA_PATH`.
2. Update complete tier stats rather than storing tier-to-tier deltas.
3. Preserve hidden attack and armor classes; visible attack and armor alone do not calculate counter damage correctly.
4. Use the extraction helper for civ unit and technology availability, then add any passive civ bonuses that affect this app's damage model.
5. Update source URLs and snapshot metadata.
6. Run the full test suite and manually check one counter matchup in Streamlit.

The loader rejects duplicate IDs, unknown applicability references, incomplete combat armor, malformed modifiers, and unsupported provenance URLs.
