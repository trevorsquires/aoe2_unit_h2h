# AoE2 Damage Lab

The repository also includes an [AoE2 Build Planner](build_planner/README.md), a
separate Streamlit dashboard with a one-second economy simulation, editable build
steps, resource and villager timelines, and adjustable gathering assumptions.
Run it with `.venv/bin/python -m streamlit run build_planner/app.py` or choose
**AoE2 Build Planner** in VS Code's Run and Debug menu. For Streamlit Community
Cloud, use `build_planner/app.py` as the main file path.

A local Streamlit application for comparing one successful primary hit between civilization-specific units in Age of Empires II: Definitive Edition.

## Run locally

This repository includes VS Code launch configurations. Open the Run and Debug panel, choose **AoE2 Damage Lab**, and press **F5**. VS Code uses the project-local `.venv` configured in `.vscode/settings.json`. The **AoE2 Matchup Lab** configuration starts the deterministic composition app.

On macOS or Linux, create and run the environment manually with:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[test]"
.venv/bin/python -m streamlit run app.py
```

On Windows PowerShell, use:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[test]"
.venv\Scripts\python -m streamlit run app.py
```

Run the deterministic matchup lab with:

```powershell
.venv\Scripts\python -m streamlit run matchup_app.py
```

On macOS or Linux, replace `.venv\Scripts\python` with `.venv/bin/python` in the commands below.

Run the tests with:

```powershell
.venv\Scripts\python -m pytest
```

## What is modeled

- Generic Barracks, Archery Range, Stable, and common Siege Workshop lines.
- Civilization-specific unit tiers and result-affecting research for the civs configured in the damage dataset, filtered by the selected age, plus a Generic Civ option with every configured unit and upgrade.
- Base melee/pierce damage, hidden bonus attack and armor classes, HP, and configured passive civ bonuses that affect primary-hit damage.
- Damage in both directions and primary hits required to reduce the target below 1 HP.

The MVP assumes a successful primary hit at equal elevation. It does not model accuracy, missed-projectile damage, extra projectiles, splash/tapering, attack speed, range, charged attacks, garrison effects, or research costs.

## Data maintenance

Combat data is stored by theme in [`data/unit_lines.yaml`](data/unit_lines.yaml), [`data/technologies.yaml`](data/technologies.yaml), [`data/civilizations.yaml`](data/civilizations.yaml), and [`data/metadata.yaml`](data/metadata.yaml). The deterministic late-game lab uses [`data/compositions.yaml`](data/compositions.yaml). These are stable filenames containing the single current copy of each dataset; updates replace their contents rather than creating dated snapshots. Unit combat stats are stored locally. Civilization tech-tree availability and configured civ bonuses should be sourced from [aoe2techtree.net](https://aoe2techtree.net/); the app never scrapes at runtime.

The current data includes Italians, Portuguese, and Vietnamese. It includes the configured generic land units plus Genoese Crossbowmen, Condottieri, Organ Guns, Caravels, Rattan Archers, Imperial Skirmishers, and Fire Lancers, with all available tiers. Chatras adds 100 Battle Elephant HP; Caravels receive applicable ranged attack research, Careening, and Dry Dock. Italian archer/Condottiero armor and gunpowder cost bonuses, Portuguese gold/ship HP bonuses, and Vietnamese Archery Range/Fire Lancer HP bonuses apply automatically.

Availability and new unit stats come from the pinned aoe2techtree revision recorded in the YAML metadata. In this revision Pavise is a passive Italian bonus, and Circumnavigation replaces the former Portuguese Carrack technology. Paper Money, Silk Road, Pirotechnia, Circumnavigation, and Arquebus do not change a successful primary hit, HP, armor, or the modeled units' purchase costs, so they are not research checkboxes. Organ Gun extra projectiles, Caravel pass-through damage, and Fire Lancer charged attacks remain outside the primary-hit model. Caravel ship HP bonuses use the selected tier's age; advancing to Imperial Age without upgrading the Caravel is not separately modeled. Common naval lines, noncombat units, buildings (including Feitoria), and ally-granted team units remain outside the configured roster.

Each side of the damage lab has its own age selector. A selected age exposes unit tiers and research unlocked in that age or earlier, and the newest available tier is selected by default. For example, Castle Age includes Long Swordsmen, Iron Casting, and Chain Mail Armor, while excluding Champions, Blast Furnace, and Plate Mail Armor. Older tiers remain selectable because units can survive into later ages. Civilization bonuses that move a tier to an earlier age are a known future extension; availability currently follows the age recorded on the shared unit tier.

To generate a YAML starting point for another civ from the aoe2techtree JSON export:

```powershell
.venv\Scripts\python scripts\extract_techtree_subset.py --civs Armenians
```

Use `--data-json` and `--strings-json` to point at cached copies of the upstream JSON files when working offline.

When updating balance data:

1. Edit the relevant thematic YAML file in place; do not create dated copies.
2. Update complete tier stats rather than storing tier-to-tier deltas.
3. Record the normal availability age on every unit tier and technology.
4. Preserve hidden attack and armor classes; visible attack and armor alone do not calculate counter damage correctly.
5. Use the extraction helper for civ unit and technology availability, then add any passive civ bonuses that affect this app's damage model.
6. Update source URLs and provenance metadata.
7. Run the full test suite and manually check one counter matchup in Streamlit.

The loader rejects duplicate IDs, unknown applicability references, incomplete combat armor, malformed modifiers, and unsupported provenance URLs.
