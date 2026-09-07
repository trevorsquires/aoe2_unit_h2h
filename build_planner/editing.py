"""Structural table edits that preserve existing instructions and references."""

from build_planner.models import editor_rows


def insert_row(rows: list[dict], position: int) -> tuple[list[dict], str]:
    if type(position) is not int or not 0 <= position <= len(rows):
        raise ValueError("Choose a position within the plan or at its end.")
    if len(rows) >= 200:
        raise ValueError("Keep the plan to 200 steps or fewer.")
    # Materialize implicit IDs before positions change. Do not validate the
    # whole plan: insertion must also work while a user is fixing a broken row.
    updated = editor_rows(rows)
    used = {str(row["ID"]) for row in updated}
    used.update(str(row["Value"]) for row in updated if row["Trigger"] == "Step completed")
    number = 1
    while f"step-{number}" in used:
        number += 1
    name = f"step-{number}"
    updated.insert(position, {
        "ID": name, "Trigger": "Game time", "Value": "00:00", "Action": "Assign",
        "Target": "Wood", "Selection": "Specific villagers", "Villagers": "",
        "From job": "", "Workers": "1", "Count": 1,
    })
    return updated, name
