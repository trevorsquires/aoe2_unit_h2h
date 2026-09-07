"""Extract local damage-lab civ availability from aoe2techtree data.

This script reads the Siege Engineers aoe2techtree JSON export and prints the
subset of unit tiers and result-affecting technologies understood by this app.
It intentionally keeps the local id mappings in one place so adding another civ
usually means rerunning this script, then adding any damage-relevant passive
bonuses that need local modeling.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path
from typing import Any, Iterable


DATA_URL = "https://raw.githubusercontent.com/SiegeEngineers/aoe2techtree/refs/heads/master/data/data.json"
STRINGS_URL = (
    "https://raw.githubusercontent.com/SiegeEngineers/aoe2techtree/refs/heads/master/data/locales/en/strings.json"
)

LOCAL_UNIT_TIERS = {
    "villager": [("villager", 83)],
    "militia": [
        ("militia", 74),
        ("man_at_arms", 75),
        ("long_swordsman", 77),
        ("two_handed_swordsman", 473),
        ("champion", 567),
    ],
    "spearman": [("spearman", 93), ("pikeman", 358), ("halberdier", 359)],
    "archer": [("archer", 4), ("crossbowman", 24), ("arbalester", 492)],
    "skirmisher": [("skirmisher", 7), ("elite_skirmisher", 6), ("imperial_skirmisher", 1155)],
    "cavalry_archer": [("cavalry_archer", 39), ("heavy_cavalry_archer", 474)],
    "hand_cannoneer": [("hand_cannoneer", 5)],
    "rattan_archer": [("rattan_archer", 1129), ("elite_rattan_archer", 1131)],
    "genoese_crossbowman": [("genoese_crossbowman", 866), ("elite_genoese_crossbowman", 868)],
    "condottiero": [("condottiero", 882)],
    "organ_gun": [("organ_gun", 1001), ("elite_organ_gun", 1003)],
    "caravel": [("caravel", 1004), ("elite_caravel", 1006)],
    "fire_lancer": [("fire_lancer", 1901), ("elite_fire_lancer", 1903)],
    "scout_cavalry": [("scout_cavalry", 448), ("light_cavalry", 546), ("hussar", 441)],
    "knight": [("knight", 38), ("cavalier", 283), ("paladin", 569)],
    "camel_rider": [("camel_rider", 329), ("heavy_camel_rider", 330)],
    "imperial_camel_rider": [("imperial_camel_rider", 207)],
    "battle_elephant": [("battle_elephant", 1132), ("elite_battle_elephant", 1134)],
    "steppe_lancer": [("steppe_lancer", 1370), ("elite_steppe_lancer", 1372)],
    "centurion": [("centurion", 1735), ("elite_centurion", 1737)],
    "tarkan": [("tarkan", 755), ("elite_tarkan", 757)],
    "conquistador": [("conquistador", 771), ("elite_conquistador", 773)],
    "huskarl": [("huskarl", 41), ("elite_huskarl", 555)],
    "ghulam": [("ghulam", 1747), ("elite_ghulam", 1749)],
    "throwing_axeman": [("throwing_axeman", 281), ("elite_throwing_axeman", 531)],
    "ram": [("battering_ram", 125), ("capped_ram", 422), ("siege_ram", 548)],
    "mangonel": [("mangonel", 280), ("onager", 550), ("siege_onager", 588)],
    "scorpion": [("scorpion", 279), ("heavy_scorpion", 542)],
    "bombard_cannon": [("bombard_cannon", 36)],
}

LOCAL_TECHS = {
    "loom": 22,
    "forging": 67,
    "iron_casting": 68,
    "blast_furnace": 75,
    "fletching": 199,
    "bodkin_arrow": 200,
    "bracer": 201,
    "chemistry": 47,
    "scale_mail": 74,
    "chain_mail": 76,
    "plate_mail": 77,
    "gambesons": 875,
    "padded_archer": 211,
    "leather_archer": 212,
    "ring_archer": 219,
    "scale_barding": 81,
    "chain_barding": 82,
    "plate_barding": 80,
    "bloodlines": 435,
    "parthian_tactics": 436,
    "chatras": 628,
    "careening": 374,
    "dry_dock": 375,
}


def load_json(path: Path | None, url: str) -> Any:
    if path is not None:
        return json.loads(path.read_text(encoding="utf-8"))
    with urllib.request.urlopen(url, timeout=30) as response:
        return json.load(response)


def ordered_available_tiers(unit_ids: set[int], local_lines: Iterable[str]) -> dict[str, list[str]]:
    available: dict[str, list[str]] = {}
    for line_id in local_lines:
        tiers = [tier_id for tier_id, unit_id in LOCAL_UNIT_TIERS[line_id] if unit_id in unit_ids]
        if tiers:
            available[line_id] = tiers
    return available


def available_techs(tech_ids: set[int]) -> list[str]:
    return [local_id for local_id, tech_id in LOCAL_TECHS.items() if tech_id in tech_ids]


def yaml_list(values: list[str]) -> str:
    return "[" + ", ".join(values) + "]"


def print_civ(civ_name: str, civ: dict[str, Any], local_lines: list[str]) -> None:
    available = ordered_available_tiers(set(civ.get("Unit", [])), local_lines)
    # Naval research is only relevant when a configured ship is available.
    techs = [
        tech for tech in available_techs(set(civ.get("Tech", [])))
        if tech not in {"careening", "dry_dock"} or "caravel" in available
    ]
    civ_id = civ_name.lower().replace(" ", "_")

    print(f"  - id: {civ_id}")
    print(f"    name: {civ_name}")
    print(f'    source: "https://aoe2techtree.net/#{civ_name.replace(" ", "%20")}"')
    print("    available_tiers:")
    for line_id, tier_ids in available.items():
        print(f"      {line_id}: {yaml_list(tier_ids)}")
    print(f"    technologies: {yaml_list(techs)}")
    print("    bonuses: []")
    print()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-json", type=Path, help="Path to cached aoe2techtree data.json")
    parser.add_argument("--strings-json", type=Path, help="Path to cached strings.json; accepted for symmetry")
    parser.add_argument("--civs", nargs="+", required=True, help="Civilization names, e.g. Franks Hindustanis")
    parser.add_argument(
        "--lines",
        nargs="+",
        choices=sorted(LOCAL_UNIT_TIERS),
        default=list(LOCAL_UNIT_TIERS),
        help="Restrict output to specific local unit lines",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    data = load_json(args.data_json, DATA_URL)
    if args.strings_json is not None:
        load_json(args.strings_json, STRINGS_URL)
    civs = data.get("civs", {})
    if not isinstance(civs, dict):
        print("aoe2techtree data.json did not contain a civs mapping", file=sys.stderr)
        return 1

    missing = [name for name in args.civs if name not in civs]
    if missing:
        print(f"Unknown civs in aoe2techtree data: {', '.join(missing)}", file=sys.stderr)
        return 1

    for name in args.civs:
        print_civ(name, civs[name], args.lines)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
