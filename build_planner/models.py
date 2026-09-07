"""Plan inputs and editable assumptions; all durations use game seconds."""

from dataclasses import dataclass, field
import json
import math
from pathlib import Path
import re

RULES = json.loads(Path(__file__).with_name("rules.json").read_text())
ITEMS = RULES["items"]
ARABIA_SCOUT_RUSH_CASTLE_DROP = "Arabia scout rush castle drop"
RESOURCES = ("food", "wood", "gold", "stone")
JOBS = ("Sheep", "Hunt", "Berries", "Farm", "Wood", "Gold", "Stone", "Idle")
ACTIONS = ("Assign", "Build", "Research", "Train")
TRIGGERS = ("Game time", "Villager count", "Resource available", "Food depleted", "Step completed")
SELECTIONS = ("Specific villagers", "From job")


def clock(seconds: int) -> str:
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def parse_time(value: str) -> int:
    if not re.fullmatch(r"\d{1,2}:[0-5]\d", str(value)):
        raise ValueError("Time must use MM:SS, for example 06:30.")
    minutes, seconds = map(int, value.split(":"))
    return minutes * 60 + seconds


def parse_villagers(value: str) -> tuple[int, ...]:
    result = set()
    for part in str(value).split(","):
        match = re.fullmatch(r"\s*(\d+)(?:\s*-\s*(\d+))?\s*", part)
        if not match:
            raise ValueError("Villagers must be numbers or ranges, such as 1-6, 10.")
        first, last = int(match[1]), int(match[2] or match[1])
        if not 1 <= first <= last <= 200:
            raise ValueError("Villager numbers must be between 1 and 200, in ascending ranges.")
        result.update(range(first, last + 1))
    return tuple(sorted(result))


@dataclass(frozen=True)
class Step:
    at: int
    action: str
    target: str
    villagers: tuple[int, ...] = ()
    count: int = 1
    trigger: str = "Game time"
    value: str = ""
    source_job: str = ""
    selection_count: int | None = 1  # None means all currently available workers.
    step_id: str = ""

    @property
    def trigger_label(self) -> str:
        return f"{self.trigger}: {clock(self.at) if self.trigger == 'Game time' else self.value}"

    def resource_threshold(self, farm_cost: float) -> tuple[str, float]:
        if self.value.lower() == "can afford a farm":
            return "wood", farm_cost
        match = re.fullmatch(r"(\d+(?:\.\d+)?)\s+(food|wood|gold|stone)", self.value, re.I)
        if not match or not 0 < float(match[1]) <= 10000:
            raise ValueError("Resource value must be, for example, '60 Wood' or 'Can afford a farm'.")
        return match[2].lower(), float(match[1])

    def validate(self):
        if type(self.at) is not int or not 0 <= self.at <= 3600:
            raise ValueError("Step times must be integer seconds between 0 and 3600.")
        choices = {
            "Assign": JOBS,
            "Build": [k for k, v in ITEMS.items() if v["kind"] == "building" and k != "Farm"],
            "Research": [k for k, v in ITEMS.items() if v["kind"] == "tech"],
            "Train": [k for k, v in ITEMS.items() if v["kind"] == "unit" and k != "Villager"],
        }
        if self.action not in choices or self.target not in choices[self.action]:
            raise ValueError(f"Unsupported action/target: {self.action} / {self.target}.")
        if self.action in ("Assign", "Build") and not self.villagers and not self.source_job:
            raise ValueError(f"{self.action} needs villager numbers.")
        if self.source_job:
            if self.action not in ("Assign", "Build") or self.source_job not in JOBS:
                raise ValueError("From job is only available for Assign and Build, using a supported job.")
            if self.villagers:
                raise ValueError("Choose specific villagers or From job, not both.")
            if self.selection_count is not None and (type(self.selection_count) is not int or not 1 <= self.selection_count <= 200):
                raise ValueError("Workers must be a whole number from 1 to 200, or All.")
        if any(type(v) is not int or not 1 <= v <= 200 for v in self.villagers):
            raise ValueError("Villager numbers must be integers from 1 to 200.")
        if len(set(self.villagers)) != len(self.villagers):
            raise ValueError("A villager cannot be listed twice in a step.")
        if type(self.count) is not int or not 1 <= self.count <= 100:
            raise ValueError("Unit count must be an integer from 1 to 100.")
        if self.trigger not in TRIGGERS:
            raise ValueError("Unsupported trigger.")
        if self.trigger == "Villager count" and (not self.value.isdigit() or not 1 <= int(self.value) <= 199):
            raise ValueError("Villager count must be a whole number from 1 to 199.")
        if self.trigger == "Resource available":
            self.resource_threshold(60)
        if self.trigger == "Food depleted" and self.value not in ("Sheep", "Hunt", "Berries"):
            raise ValueError("Food depleted must specify Sheep, Hunt, or Berries.")
        if self.trigger == "Step completed" and not self.value:
            raise ValueError("Step completed needs the referenced step ID, for example s3.")
        if self.step_id and not re.fullmatch(r"[A-Za-z0-9_-]+", self.step_id):
            raise ValueError("Step IDs use letters, numbers, underscores, or hyphens.")


def validate_plan(steps: list[Step]) -> dict[str, int]:
    if len(steps) > 200:
        raise ValueError("Keep the plan to 200 steps or fewer.")
    ids = {}
    for i, step in enumerate(steps):
        step.validate()
        name = step.step_id or f"s{i + 1}"
        if name in ids:
            raise ValueError(f"Duplicate step ID: {name}.")
        ids[name] = i
    for i, step in enumerate(steps):
        seen = {i}
        while step.trigger == "Step completed":
            if step.value not in ids:
                raise ValueError(f"Unknown step ID: {step.value}. Update references when deleting or renaming a step.")
            parent = ids[step.value]
            if parent in seen:
                raise ValueError("Step completed triggers cannot reference themselves or form a cycle.")
            seen.add(parent)
            step = steps[parent]
    return ids


@dataclass
class Assumptions:
    rates: dict[str, float] = field(default_factory=lambda: {
        "Sheep": .31, "Hunt": .38, "Berries": .31, "Farm": .32,
        "Wood": .35, "Gold": .35, "Stone": .33,
    })
    supplies: dict[str, float] = field(default_factory=lambda: {
        "Sheep": 700., "Hunt": 650., "Berries": 750.,
    })
    starting_resources: dict[str, float] = field(default_factory=lambda: {
        "food": 200., "wood": 200., "gold": 100., "stone": 200.,
    })
    starting_villagers: int = 3
    starting_houses: int = 0
    villager_seconds: int = 25
    walking_seconds: int = 5
    construction_multiplier: float = 1.
    farm_food: float = 175.
    farm_wood: float = 60.
    reseed: bool = True

    def validate(self):
        for mapping, expected in [(self.rates, set(JOBS) - {"Idle"}),
                                  (self.supplies, {"Sheep", "Hunt", "Berries"}),
                                  (self.starting_resources, set(RESOURCES))]:
            if set(mapping) != expected:
                raise ValueError("Assumptions contain missing or unknown resources/jobs.")
            if any(not isinstance(v, (float, int)) or not math.isfinite(v) or v < 0 for v in mapping.values()):
                raise ValueError("Rates, supplies, and starting resources must be finite and nonnegative.")
        if any(v > 2 for v in self.rates.values()):
            raise ValueError("Collection rates must be at most 2 resources per second.")
        if any(v > 10000 for v in (*self.supplies.values(), *self.starting_resources.values())):
            raise ValueError("Starting resources and food pools must be at most 10,000.")
        for name, low, high in [("starting_villagers", 1, 100), ("starting_houses", 0, 39),
                                ("villager_seconds", 1, 300), ("walking_seconds", 0, 120)]:
            value = getattr(self, name)
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"Invalid {name.replace('_', ' ')}.")
        for name in ("construction_multiplier", "farm_food", "farm_wood"):
            value = getattr(self, name)
            if not isinstance(value, (float, int)) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name.replace('_', ' ')} must be positive and finite.")
        if not .1 <= self.construction_multiplier <= 5 or not 1 <= self.farm_food <= 1000 or not 1 <= self.farm_wood <= 500:
            raise ValueError("Construction multiplier must be 0.1–5, farm food 1–1000, and farm wood 1–500.")
        if type(self.reseed) is not bool:
            raise ValueError("Automatic reseeding must be true or false.")
        if self.starting_villagers + 1 > min(200, 5 + self.starting_houses * 5):
            raise ValueError("Starting villagers plus the scout exceed starting housing capacity.")


def example_plan() -> list[dict]:
    """An editable demonstration, deliberately not a competitive build order."""
    def row(time, action, target, villagers="", count=1):
        return {"Time": time, "Action": action, "Target": target, "Villagers": villagers, "Count": count}
    return [
        row("00:00", "Assign", "Wood", "7-10"),
        row("00:00", "Assign", "Berries", "11-14"),
        row("00:00", "Assign", "Hunt", "15-18"),
        row("00:00", "Assign", "Wood", "19-22"),
        row("00:00", "Assign", "Gold", "23-26"),
        row("00:00", "Assign", "Wood", "27-30"),
        row("00:00", "Build", "House", "1-2"),
        row("00:20", "Build", "House", "1"),
        row("01:40", "Build", "Lumber Camp", "7"),
        row("03:00", "Build", "Mill", "11"),
        row("03:30", "Build", "House", "7"),
        row("04:30", "Assign", "Hunt", "1-6"),
        row("05:30", "Build", "House", "8"),
        row("07:00", "Build", "Barracks", "9-10"),
        row("07:30", "Assign", "Farm", "1-6"),
        row("07:30", "Research", "Loom"),
        row("08:00", "Research", "Feudal Age"),
        row("08:30", "Assign", "Farm", "15-18"),
        row("10:00", "Build", "House", "7"),
        row("10:00", "Build", "Mining Camp", "23"),
        row("10:30", "Build", "Stable", "9-10"),
        row("10:30", "Research", "Double-Bit Axe"),
        row("11:00", "Train", "Scout Cavalry", count=3),
        row("12:00", "Build", "House", "8"),
        row("13:00", "Assign", "Farm", "11-14"),
        row("14:00", "Build", "Blacksmith", "9-10"),
        row("15:00", "Build", "House", "7"),
        row("17:00", "Research", "Castle Age"),
    ]


def steps_from_rows(rows) -> list[Step]:
    steps = []
    for i, row in enumerate(rows, 1):
        try:
            action = row["Action"]
            count = float(row.get("Count", 1)) if action == "Train" else 1
            if not math.isfinite(count) or count != int(count):
                raise ValueError("Count must be a whole number.")
            trigger = row.get("Trigger", "Game time")
            value = str(row.get("Value", row.get("Time", "00:00"))).strip()
            selection = row.get("Selection", "Specific villagers")
            source = str(row.get("From job", "")).strip() if selection == "From job" and action in ("Assign", "Build") else ""
            if selection not in SELECTIONS:
                raise ValueError("Selection must be Specific villagers or From job.")
            worker_count = str(row.get("Workers", "1")).strip()
            if source and worker_count.lower() != "all" and not worker_count.isdigit():
                raise ValueError("Workers must be a whole number or All.")
            if selection == "From job" and action in ("Assign", "Build") and not source:
                raise ValueError("Choose a source in From job.")
            step = Step(parse_time(value) if trigger == "Game time" else 0, action, row["Target"],
                        parse_villagers(row["Villagers"]) if action in ("Assign", "Build") and not source else (), int(count),
                        trigger, value if trigger != "Game time" else "", source,
                        None if source and worker_count.lower() == "all" else int(worker_count) if source else 1,
                        str(row.get("ID") or f"s{i}").strip())
            step.validate()
            steps.append(step)
        except (ValueError, TypeError, KeyError) as error:
            raise ValueError(f"Row {i}: {error}") from error
    validate_plan(steps)
    return steps


def normalize_rows(rows) -> list[dict]:
    """Keep saved/editor rows typed consistently, including unused cells."""
    return [{"ID": step.step_id, "Trigger": step.trigger,
             "Value": clock(step.at) if step.trigger == "Game time" else step.value,
             "Action": step.action, "Target": step.target,
             "Selection": "From job" if step.source_job else "Specific villagers",
             "Villagers": str(row["Villagers"]) if step.villagers else "",
             "From job": step.source_job, "Workers": "All" if step.selection_count is None else str(step.selection_count),
             "Count": step.count} for row, step in zip(rows, steps_from_rows(rows))]


def editor_rows(rows) -> list[dict]:
    """Upgrade legacy editor data without discarding incomplete user edits."""
    return [{"ID": row.get("ID") or f"s{i}", "Trigger": row.get("Trigger", "Game time"),
             "Value": row.get("Value", row.get("Time", "00:00")), "Action": row.get("Action", "Assign"),
             "Target": row.get("Target", "Wood"), "Selection": row.get("Selection", "Specific villagers"),
             "Villagers": row.get("Villagers", ""), "From job": row.get("From job", ""),
             "Workers": str(row.get("Workers", "1")), "Count": row.get("Count", 1)}
            for i, row in enumerate(rows, 1)]


def opening_plan() -> list[dict]:
    """The user's 18-villager opening expressed with explicit transitions."""
    def row(name, trigger, value, action, target, villagers="", source="", workers="1"):
        return {"ID": name, "Trigger": trigger, "Value": value, "Action": action, "Target": target,
                "Villagers": villagers, "Selection": "From job" if source else "Specific villagers",
                "From job": source, "Workers": workers, "Count": 1}
    return [
        row("house-a", "Game time", "00:00", "Build", "House", "1-2"),
        row("house-b", "Game time", "00:00", "Build", "House", "3"),
        row("first-food", "Game time", "00:00", "Assign", "Sheep", "1-6"),
        row("lumber", "Game time", "00:00", "Build", "Lumber Camp", "7"),
        row("wood", "Game time", "00:00", "Assign", "Wood", "7-8"),
        row("hunters", "Game time", "00:00", "Assign", "Hunt", "9-11"),
        row("switch-hunt", "Villager count", "9", "Assign", "Hunt", "1-6"),
        row("house-c", "Game time", "00:00", "Build", "House", "12"),
        row("mill", "Step completed", "house-c", "Build", "Mill", "12"),
        row("berries", "Game time", "00:00", "Assign", "Berries", "12-15"),
        row("late-food", "Game time", "00:00", "Assign", "Sheep", "16-18"),
        row("feudal", "Villager count", "18", "Research", "Feudal Age"),
        row("hunt-finished", "Food depleted", "Hunt", "Assign", "Sheep", source="Hunt", workers="All"),
        row("sheep-finished", "Food depleted", "Sheep", "Assign", "Wood", source="Sheep", workers="All"),
        row("first-farm", "Step completed", "feudal", "Assign", "Farm", source="Wood"),
    ]


def arabia_scout_rush_castle_drop_document() -> dict:
    """A user-saved preset bundled exactly as a v2 plan document."""
    return json.loads(Path(__file__).with_name("arabia_scout_rush_castle_drop.json").read_text())
