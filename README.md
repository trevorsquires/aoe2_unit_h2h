# AoE2 Damage Lab

A local Streamlit application for comparing one successful primary hit between generic units in Age of Empires II: Definitive Edition.

## Run locally

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[test]"
.venv\Scripts\python -m streamlit run app.py
```

Run the tests with:

```powershell
.venv\Scripts\python -m pytest
```

## What is modeled

- Generic Barracks, Archery Range, Stable, and common Siege Workshop lines.
- Base melee/pierce damage, hidden bonus attack and armor classes, HP, and result-affecting generic research.
- Damage in both directions and primary hits required to reduce the target below 1 HP.

The MVP assumes a successful primary hit at equal elevation. It does not model civilizations, accuracy, missed-projectile damage, extra projectiles, splash/tapering, attack speed, charged attacks, garrison effects, or resource efficiency.

## Data maintenance

Combat data is frozen in [`data/aoe2_de_2026-06-30.yaml`](data/aoe2_de_2026-06-30.yaml). Every unit line and upgrade includes its Age of Empires Series Wiki source. The dataset was reviewed against those pages on June 30, 2026; it is never scraped at runtime.

When updating balance data:

1. Copy the YAML to a newly dated filename and update `DEFAULT_DATA_PATH`.
2. Update complete tier stats rather than storing tier-to-tier deltas.
3. Preserve hidden attack and armor classes; visible attack and armor alone do not calculate counter damage correctly.
4. Update source URLs and snapshot metadata.
5. Run the full test suite and manually check one counter matchup in Streamlit.

The loader rejects duplicate IDs, unknown applicability references, incomplete combat armor, malformed modifiers, and non-wiki provenance URLs.
