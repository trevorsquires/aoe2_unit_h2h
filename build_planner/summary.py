"""Small deterministic summaries of completed build-planner steps."""

from build_planner.models import Step


def _time_range(first: str, last: str) -> str:
    return first if first == last else f"{first}-{last}"


def _selected_ids(step_results: list[dict]) -> set[int]:
    ids = set()
    for result in step_results:
        selected = result.get("Selected villagers")
        if not selected:
            continue
        ids.update(int(part) for part in selected.split(",") if part.strip())
    return ids


def _selection_count(step_results: list[dict]) -> int:
    return len(_selected_ids(step_results))


def _plural(count: int, singular: str, plural: str | None = None) -> str:
    return f"{count} {singular if count == 1 else plural or singular + 's'}"


def _destination(target: str) -> str:
    return "farms" if target == "Farm" else target


def summarize_build(steps: list[Step], step_results: list[dict]) -> list[dict]:
    """Collapse adjacent completed rows into player-facing build-order notes."""
    summaries = []
    seen_workers = set()
    i = 0
    while i < len(steps):
        step = steps[i]
        result = step_results[i]
        if result["Status"] != "Complete":
            summaries.append({
                "Time": result["Triggered"],
                "Summary": f"{result['Action']} {result['Target']} is still {result['Status'].lower()}",
                "Details": result["Reason"],
            })
            i += 1
            continue

        group_end = i + 1
        if step.action in ("Assign", "Build"):
            while group_end < len(steps):
                next_step = steps[group_end]
                next_result = step_results[group_end]
                if next_result["Status"] != "Complete":
                    break
                if next_step.action != step.action or next_step.target != step.target:
                    break
                if next_step.source_job != step.source_job:
                    break
                group_end += 1

        group_steps = steps[i:group_end]
        group_results = step_results[i:group_end]
        first, last = group_results[0], group_results[-1]
        total_wait = sum(int(r["Wait (s)"]) for r in group_results)
        selected_ids = _selected_ids(group_results)
        selected_count = _selection_count(group_results)
        source = step.source_job
        destination = _destination(step.target)
        first_assignment = step.action == "Assign" and not source and selected_ids and selected_ids.isdisjoint(seen_workers)

        if step.action == "Assign" and step.target == "Farm" and source:
            count = selected_count or sum(s.selection_count or 0 for s in group_steps)
            pace = " as wood allows" if total_wait else ""
            summary = f"Move {_plural(count, 'villager')} from {source} to farms{pace}"
            details = f"{_plural(count, 'villager')} assigned across {_plural(len(group_steps), 'farm step')}"
        elif step.action == "Assign" and step.target == "Farm":
            count = selected_count or sum(len(s.villagers) for s in group_steps)
            pace = " as wood allows" if total_wait else ""
            summary = (f"Next {_plural(count, 'villager')} go to farms{pace}" if first_assignment
                       else f"Assign {_plural(count, 'villager')} to farms{pace}")
            details = f"{_plural(count, 'villager')} assigned across {_plural(len(group_steps), 'farm step')}"
        elif step.action == "Build" and len(group_steps) > 1:
            summary = f"Build {_plural(len(group_steps), step.target)}"
            details = f"{_plural(selected_count, 'builder')} used"
        elif step.action == "Assign":
            count_text = _plural(selected_count, "villager") if selected_count else "villagers"
            if source:
                summary = f"Move {count_text} from {source} to {destination}"
            elif first_assignment:
                summary = f"Next {count_text} go to {destination}"
            else:
                summary = f"Assign {count_text} to {destination}"
            details = f"{_plural(selected_count, 'villager')} assigned" if selected_count else "Assignment recorded"
        elif step.action == "Build":
            summary = f"Build {step.target}"
            details = f"{_plural(selected_count, 'builder')} used" if selected_count else "Waiting for builders"
        elif step.action == "Train":
            summary = f"Train {_plural(step.count, step.target)}"
            details = f"Completed at {last['Completed']}"
        else:
            summary = f"Research {step.target}"
            details = f"Completed at {last['Completed']}"

        if total_wait:
            details = f"{details}; waited {total_wait}s after trigger"
        summaries.append({
            "Time": _time_range(first["Started"], last["Completed"]),
            "Summary": summary,
            "Details": details,
        })
        if step.action in ("Assign", "Build"):
            seen_workers.update(selected_ids)
        i = group_end
    return summaries
