"""One-second economy simulation with explicit spending and worker histories.

At t: finish tasks, evaluate triggers/attempt plan rows in table order, auto-train a
villager, prepare farms, snapshot, then gather over [t, t+1). No orders start
at the terminal boundary. Population slots are reserved at production start.
"""

from collections import Counter
from dataclasses import dataclass, field
import math

from build_planner.models import Assumptions, ITEMS, JOBS, RESOURCES, Step, clock, validate_plan


@dataclass
class Worker:
    id: int
    goal: str = "Sheep"
    until: int = 0
    task: str = ""
    farm: float | None = None


@dataclass
class Result:
    snapshots: list[dict] = field(default_factory=list)
    timeline: list[dict] = field(default_factory=list)
    steps: list[dict] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)
    milestones: dict[str, int] = field(default_factory=dict)
    triggers: list[dict] = field(default_factory=list)


def simulate(steps: list[Step], assumptions: Assumptions | None = None,
             duration: int = 1500, villager_target: int = 30,
             auto_villagers: bool = True) -> Result:
    a = assumptions or Assumptions()
    a.validate()
    if type(duration) is not int or not 1 <= duration <= 3600:
        raise ValueError("Duration must be 1–3600 whole game seconds.")
    if type(villager_target) is not int or not a.starting_villagers <= villager_target <= 199:
        raise ValueError("Villager target must be between the starting count and 199.")
    ids = validate_plan(steps)
    research = [s.target for s in steps if s.action == "Research"]
    if len(research) != len(set(research)):
        raise ValueError("Each technology or age can only be researched once.")
    result = Result()
    bank = dict(a.starting_resources)
    gathered = dict.fromkeys(RESOURCES, 0.)
    spent = dict.fromkeys(RESOURCES, 0.)
    supply = dict(a.supplies)
    workers = {i: Worker(i) for i in range(1, a.starting_villagers + 1)}
    goals = {}
    buildings = Counter({"Town Center": 1, "House": a.starting_houses})
    units = Counter({"Scout Cavalry": 1})
    techs = set()
    age = 1
    tasks = []
    progress = [dict(start=None, end=None, launched=0, finished=0, reason="", waits=0,
                     triggered=None, selected=()) for _ in steps]
    order = range(len(steps))
    active_segments = {}

    def log(t, message):
        result.events.append({"Second": t, "Time": clock(t), "Event": message})

    def segment(lane, label, category, t, group):
        previous = active_segments.get(lane)
        if previous and (previous["Activity"], previous["Category"]) == (label, category):
            previous["End"] = t + 1
        else:
            bar = {"Lane": lane, "Activity": label, "Category": category,
                   "Start": t, "End": t + 1, "Group": group}
            result.timeline.append(bar)
            active_segments[lane] = bar

    def cost_reason(cost):
        missing = [f"{math.ceil(n - bank[r] - 1e-9)} {r}" for r, n in cost.items() if bank[r] + 1e-9 < n]
        return "Need " + ", ".join(missing) if missing else ""

    def pay(cost, t, label):
        for r, n in cost.items():
            bank[r] = max(0., bank[r] - n)
            spent[r] += n
        log(t, f"{label}: spent " + ", ".join(f"{n:g} {r}" for r, n in cost.items()))

    def population():
        return len(workers) + sum(units.values())

    def capacity():
        return min(200, 5 + 5 * buildings["House"])

    def reserved():
        return sum(task["kind"] == "unit" for task in tasks)

    def facility_for(name):
        occupied = {task.get("facility") for task in tasks}
        return next((f"{name} {i}" for i in range(1, buildings[name] + 1)
                     if f"{name} {i}" not in occupied), None)

    def prerequisites(target):
        item = ITEMS[target]
        if age < item["age"]:
            return f"Need {['', 'Dark', 'Feudal', 'Castle'][item['age']]} Age"
        missing = [b for b in item["requires"] if not buildings[b]]
        if missing:
            return "Need " + ", ".join(missing)
        if target == "Feudal Age":
            if sum(buildings[b] > 0 for b in ("Mill", "Lumber Camp", "Mining Camp", "Barracks")) < 2:
                return "Need two different Dark Age buildings (House excluded)"
        if target == "Castle Age":
            if sum(buildings[b] > 0 for b in ("Stable", "Archery Range", "Blacksmith", "Market")) < 2:
                return "Need two different Feudal Age buildings"
        return ""

    def start_task(t, kind, name, seconds, index=None, ids=(), facility=None):
        task = dict(kind=kind, name=name, end=t + seconds, index=index, ids=ids, facility=facility)
        tasks.append(task)
        if index is not None:
            state = progress[index]
            if state["start"] is None:
                state["start"] = t
            state["launched"] += 1
        return task

    def move(worker, goal, t):
        changed = worker.goal != goal
        worker.goal = goal
        if changed and worker.until <= t and a.walking_seconds:
            worker.until = t + a.walking_seconds
            worker.task = "Walking"

    def trigger_ready(step, t):
        if step.trigger == "Game time":
            return t >= step.at
        if step.trigger == "Villager count":
            return len(workers) >= int(step.value)
        if step.trigger == "Resource available":
            resource, threshold = step.resource_threshold(a.farm_wood)
            return bank[resource] + 1e-9 >= threshold
        if step.trigger == "Food depleted":
            return supply[step.value] <= 1e-9
        return progress[ids[step.value]]["end"] is not None

    def select_workers(step, t):
        if not step.source_job:
            return step.villagers, ""
        available = tuple(w.id for w in workers.values() if w.goal == step.source_job and w.until <= t)
        if not available or (step.selection_count is not None and len(available) < step.selection_count):
            return (), f"Need {step.selection_count or 'available'} workers from {step.source_job}"
        return available if step.selection_count is None else available[:step.selection_count], ""

    def pending_tc_research():
        # Dormant triggers and impossible building/age prerequisites never hold
        # the TC hostage. Once eligible, research may save up its resource cost.
        return any(s.action == "Research" and ITEMS[s.target]["facility"] == "Town Center"
                   and progress[i]["triggered"] is not None and progress[i]["end"] is None
                   and not prerequisites(s.target) for i, s in enumerate(steps))

    for t in range(duration + 1):
        # Completions happen at the boundary, before new orders and gathering.
        for task in list(tasks):
            if task["end"] > t:
                continue
            tasks.remove(task)
            name = task["name"]
            if task["kind"] == "building":
                buildings[name] += 1
                for vid in task["ids"]:
                    workers[vid].until = t + a.walking_seconds
                    workers[vid].task = "Walking" if a.walking_seconds else ""
            elif task["kind"] == "tech":
                techs.add(name)
                if name in ("Feudal Age", "Castle Age"):
                    age = 2 if name == "Feudal Age" else 3
                    result.milestones[name] = t
            elif task["kind"] == "unit":
                if name == "Villager":
                    vid = len(workers) + 1
                    worker = Worker(vid)
                    workers[vid] = worker
                    move(worker, goals.get(vid, "Sheep"), t)
                else:
                    units[name] += 1
            if task["index"] is not None:
                state = progress[task["index"]]
                state["finished"] += 1
                needed = steps[task["index"]].count if task["kind"] == "unit" else 1
                if state["finished"] == needed:
                    state["end"] = t
            log(t, f"{name} completed" + (f" (villager #{len(workers)})" if name == "Villager" else ""))

        # One producer queue per building. Earlier pending rows reserve that
        # producer type, making order deterministic even while saving resources.
        claimed = set()
        tc_reason = "Production off" if not auto_villagers else "Villager target reached"
        if t < duration:
            for i in order:
                step, state = steps[i], progress[i]
                state["reason"] = ""
                if state["end"] is not None:
                    continue
                if state["triggered"] is None:
                    if not trigger_ready(step, t):
                        continue
                    state["triggered"] = t
                    log(t, f"Step {step.step_id or f's{i + 1}'} triggered: {step.trigger_label}")
                    result.triggers.append({"Lane": f"{i + 1:02d} · {step.target}", "Second": t,
                                            "Time": clock(t), "Trigger": step.trigger_label})
                needed = step.count if step.action == "Train" else 1
                if state["launched"] >= needed:
                    continue
                selected, reason = select_workers(step, t) if step.action in ("Assign", "Build") else ((), "")
                if step.action == "Assign":
                    # Farm transitions are atomic: the workers keep their old
                    # jobs until present, available, and all needed plots paid.
                    new_farms = []
                    if step.target == "Farm" and not reason:
                        if any(vid not in workers for vid in selected):
                            reason = "Waiting for specified villagers to be born"
                        elif any(workers[vid].until > t for vid in selected):
                            reason = "Specified farmers are busy or walking"
                        else:
                            new_farms = [vid for vid in selected if (workers[vid].farm or 0) <= 1e-9]
                            reason = cost_reason({"wood": a.farm_wood * len(new_farms)})
                    if reason:
                        state["reason"] = reason
                        state["waits"] += 1
                        continue
                    for vid in selected:
                        goals[vid] = step.target
                        if vid in workers:
                            move(workers[vid], step.target, t)
                    for vid in new_farms:
                        worker = workers[vid]
                        pay({"wood": a.farm_wood}, t, f"Villager #{vid}: farm planted")
                        worker.farm = a.farm_food + (75 if "Horse Collar" in techs else 0)
                        worker.until = max(t, worker.until) + math.ceil(ITEMS["Farm"]["seconds"] * a.construction_multiplier)
                        worker.task = "Build Farm"
                    state.update(start=t, end=t, launched=1, finished=1)
                    state["selected"] = selected
                    log(t, f"Step {i + 1}: assigned villagers {', '.join(map(str, selected))} to {step.target}")
                    continue
                item = ITEMS[step.target]
                reason = reason or prerequisites(step.target)
                facility = None
                if step.action in ("Train", "Research"):
                    kind = item["facility"]
                    if kind in claimed:
                        reason = reason or f"Earlier order at {kind}"
                    if not prerequisites(step.target):
                        claimed.add(kind)
                    facility = facility_for(kind)
                    if not buildings[kind]:
                        reason = reason or f"Need {kind}"
                    elif not facility:
                        reason = reason or f"{kind} busy"
                if step.action == "Build":
                    if any(vid not in workers for vid in selected):
                        reason = reason or "Waiting for specified villagers to be born"
                    elif any(workers[vid].until > t for vid in selected):
                        reason = reason or "Specified builders are busy or walking"
                if step.action == "Train" and population() + reserved() >= capacity():
                    reason = reason or "Population cap: need House"
                reason = reason or cost_reason(item["cost"])
                if reason:
                    state["reason"] = reason
                    state["waits"] += 1
                    continue
                pay(item["cost"], t, f"Step {i + 1}: {step.target} started")
                seconds = item["seconds"]
                if step.action == "Build":
                    seconds = math.ceil(seconds * a.construction_multiplier * 3 / (len(selected) + 2))
                    seconds += a.walking_seconds
                    for vid in selected:
                        workers[vid].until = t + seconds
                        workers[vid].task = f"Build {step.target}"
                state["selected"] = selected
                start_task(t, item["kind"], step.target, seconds, i, selected, facility)

            # Planned TC research saves up by suspending automatic villagers
            # once due; it never cancels a villager already being trained.
            pending_tc = pending_tc_research()
            if auto_villagers and len(workers) < villager_target and facility_for("Town Center"):
                tc_reason = ("Waiting for planned TC research" if pending_tc else
                             "Population cap: need House" if population() + reserved() >= capacity() else
                             cost_reason(ITEMS["Villager"]["cost"]))
                if not tc_reason:
                    pay(ITEMS["Villager"]["cost"], t, "Villager started")
                    start_task(t, "unit", "Villager", a.villager_seconds, facility="Town Center 1")

            # Each farmer retains a personal plot when temporarily reassigned.
            # New plots/reseeds consume wood and worker time, never free food.
            for worker in workers.values():
                if worker.until > t or worker.goal != "Farm":
                    continue
                if worker.farm is None or (worker.farm <= 1e-9 and a.reseed):
                    if bank["wood"] + 1e-9 >= a.farm_wood:
                        pay({"wood": a.farm_wood}, t, f"Villager #{worker.id}: farm planted")
                        worker.farm = a.farm_food + (75 if "Horse Collar" in techs else 0)
                        worker.until = t + math.ceil(ITEMS["Farm"]["seconds"] * a.construction_multiplier)
                        worker.task = "Build Farm"

        labels = {}
        counts = Counter()
        incomes = dict.fromkeys(RESOURCES, 0.)
        groups = {}
        for worker in workers.values():
            if worker.until > t:
                label = worker.task
                category = "Walking" if label == "Walking" else "Building"
            elif worker.goal in supply and supply[worker.goal] <= 1e-9:
                label, category = f"Idle: {worker.goal} depleted", "Idle"
            elif worker.goal == "Farm" and (worker.farm or 0) <= 1e-9:
                label, category = ("Idle: farm needs wood" if worker.farm is None or a.reseed
                                   else "Idle: farm depleted"), "Idle"
            else:
                label = category = worker.goal
            labels[worker.id] = (label, category)
            counts[category] += 1
            if category in a.rates:
                groups.setdefault(category, []).append(worker)

        # Calculate and cap the actual next second's income, shared fairly when
        # several workers exhaust a natural source in the same second.
        deltas = []
        for job, group in groups.items():
            rate = a.rates[job]
            if job == "Wood" and "Double-Bit Axe" in techs:
                rate *= 1.2
            if job == "Gold" and "Gold Mining" in techs:
                rate *= 1.15
            resource = job.lower() if job in ("Wood", "Gold", "Stone") else "food"
            per_worker = min(rate, supply[job] / len(group)) if job in supply else rate
            total = 0.
            for worker in group:
                amount = min(per_worker, worker.farm) if job == "Farm" else per_worker
                total += amount
                deltas.append((worker, job, amount))
            incomes[resource] += total

        tc_task = next((task for task in tasks if task.get("facility") == "Town Center 1"), None)
        if t == duration and not tc_task and auto_villagers and len(workers) < villager_target:
            pending_tc = pending_tc_research()
            tc_reason = ("Waiting for planned TC research" if pending_tc else
                         "Population cap: need House" if population() + reserved() >= capacity() else
                         cost_reason(ITEMS["Villager"]["cost"]) or "Ready to train villager")
        tc_label = tc_task["name"] if tc_task else tc_reason
        snapshot = {"Second": t, "Time": clock(t), "Age": ["", "Dark", "Feudal", "Castle"][age],
                    "Villagers": len(workers), "Population": population(), "Capacity": capacity(),
                    "Military": sum(units.values()), "TC": tc_label,
                    "Buildings": dict(buildings), "Units": dict(units), "Technologies": sorted(techs)}
        for r in RESOURCES:
            snapshot[r.title()] = bank[r]
            snapshot[f"{r.title()} / min"] = incomes[r] * 60
            snapshot[f"{r.title()} gathered"] = gathered[r]
            snapshot[f"{r.title()} spent"] = spent[r]
        for job in (*JOBS, "Building", "Walking"):
            snapshot[f"V {job}"] = counts[job]
        for job, amount in supply.items():
            snapshot[f"Remaining {job}"] = amount
        result.snapshots.append(snapshot)
        if t == duration:
            break
        segment("Town Center", tc_label, "Research" if tc_task and tc_task["kind"] == "tech"
                else "Training" if tc_task else "Idle", t, "Production")
        for vid, (label, category) in labels.items():
            segment(f"Villager {vid:03d}", label, category, t, "Villagers")
        for i, step in enumerate(steps):
            state = progress[i]
            lane = f"{i + 1:02d} · {step.target}"
            running = any(task["index"] == i for task in tasks)
            if running:
                segment(lane, step.target, "Building" if step.action == "Build" else
                        "Research" if step.action == "Research" else "Training", t, "Plan")
            elif state["triggered"] is None:
                segment(lane, "Awaiting " + step.trigger_label, "Awaiting trigger", t, "Plan")
            elif state["end"] == t and step.action == "Assign":
                segment(lane, f"Assign {', '.join(map(str, state['selected']))} to {step.target}", "Assignment", t, "Plan")
            elif state["reason"]:
                # Keep stable reasons in the visualization; exact shortfall is
                # available in the final step status and per-second balances.
                reason = state["reason"]
                category = "Waiting"
                if reason.startswith("Need ") and any(r in reason for r in RESOURCES):
                    reason = "Waiting for resources"
                segment(lane, reason, category, t, "Plan")
            else:
                active_segments.pop(lane, None)

        for r, amount in incomes.items():
            bank[r] += amount
            gathered[r] += amount
        for worker, job, amount in deltas:
            if job == "Farm":
                worker.farm = max(0., worker.farm - amount)
            elif job in supply:
                supply[job] = max(0., supply[job] - amount)

    for i, (step, state) in enumerate(zip(steps, progress)):
        status = "Complete" if state["end"] is not None else "In progress" if state["start"] is not None else "Waiting" if state["triggered"] is not None else "Awaiting trigger"
        result.steps.append({"Step": i + 1, "Action": step.action, "Target": step.target,
                             "ID": step.step_id or f"s{i + 1}", "Trigger": step.trigger_label,
                             "Triggered": clock(state["triggered"]) if state["triggered"] is not None else "—",
                             "Started": clock(state["start"]) if state["start"] is not None else "—",
                             "Completed": clock(state["end"]) if state["end"] is not None else "—",
                             "Status": status, "Wait (s)": state["waits"],
                             "Completed units": state["finished"] if step.action == "Train" else None,
                             "Selected villagers": ", ".join(map(str, state["selected"])),
                             "Reason": ("Awaiting " + step.trigger_label) if state["triggered"] is None else state["reason"]})
    return result
