"""Run from the repository root: streamlit run build_planner/app.py."""

from dataclasses import asdict
import importlib
import json
from pathlib import Path
import sys

# Streamlit Community Cloud adds the entry-point directory to sys.path. Make
# the sibling package available without requiring an editable installation.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import altair as alt
import pandas as pd
import streamlit as st

# An already-running Streamlit server may retain the pre-trigger modules even
# after the entry point reruns. Upgrade them without restarting user sessions.
from build_planner import models as planner_models, simulation as planner_simulation

if not all(hasattr(planner_models, name) for name in ("TRIGGERS", "ARABIA_SCOUT_RUSH_CASTLE_DROP",
                                                      "arabia_scout_rush_castle_drop_document")):
    importlib.reload(planner_models)
if "triggers" not in planner_simulation.Result.__dataclass_fields__:
    importlib.reload(planner_simulation)

from build_planner.models import (
    ACTIONS, ITEMS, JOBS, RESOURCES, RULES, Assumptions, clock,
    ARABIA_SCOUT_RUSH_CASTLE_DROP, TRIGGERS, SELECTIONS, arabia_scout_rush_castle_drop_document,
    editor_rows, example_plan, opening_plan, normalize_rows, steps_from_rows,
)
from build_planner.simulation import simulate
from build_planner.editing import insert_row
from build_planner.summary import summarize_build


st.set_page_config(page_title="AoE2 Build Planner", page_icon="⏱", layout="wide")
st.title("AoE2 Build Planner")
st.caption("Sketch an opening. Follow every second. Generic civilization · one Town Center · game-clock time.")

COLORS = {
    "Sheep": "#79b85b", "Hunt": "#397e4a", "Berries": "#ae5483", "Farm": "#d1a343",
    "Wood": "#9b724e", "Gold": "#e5bd36", "Stone": "#8493a6", "Idle": "#cc6666",
    "Walking": "#b1bac5", "Building": "#4d99c7", "Research": "#8b75be",
    "Training": "#3fa79b", "Waiting": "#db9b91",
    "Awaiting trigger": "#596373", "Assignment": "#80b6bf",
}
TIME_AXIS = alt.Axis(title="Game time (MM:SS)", labelExpr="floor(datum.value / 60) + ':' + (datum.value % 60 < 10 ? '0' : '') + datum.value % 60")
RESOURCE_GROUPS = {
    "Food": ("Sheep", "Hunt", "Berries", "Farm"),
    "Wood": ("Wood",),
    "Gold": ("Gold",),
    "Stone": ("Stone",),
}

if "planner_version" not in st.session_state:
    st.session_state.planner_version = 0
    st.session_state.planner_rows = example_plan()
    st.session_state.planner_defaults = {}
    st.session_state.planner_schema = 2

# Preserve live edits when an already-open legacy dashboard reruns this update.
if st.session_state.get("planner_schema", 1) < 2:
    old_rows = [dict(row) for row in st.session_state.planner_rows]
    patch = st.session_state.get(f"planner_{st.session_state.planner_version}_editor", {})
    for index, changes in patch.get("edited_rows", {}).items():
        if int(index) < len(old_rows):
            old_rows[int(index)].update(changes)
    deleted = set(patch.get("deleted_rows", []))
    old_rows = [row for i, row in enumerate(old_rows) if i not in deleted]
    old_rows.extend(patch.get("added_rows", []))
    st.session_state.planner_rows = editor_rows(old_rows)
    st.session_state.planner_version += 1
    st.session_state.planner_schema = 2


def reset(rows, defaults=None):
    st.session_state.planner_rows = rows
    st.session_state.planner_defaults = defaults or {}
    st.session_state.planner_version += 1
    st.session_state.planner_editor_revision = 0
    st.session_state.pop("planner_insert_notice", None)


def load_plan_document(document):
    if document.get("version") not in (1, 2):
        raise ValueError("Unsupported plan format.")
    steps = steps_from_rows(document["rows"])
    loaded = Assumptions(**document["assumptions"])
    loaded.validate()
    if type(document["minutes"]) is not int or not 5 <= document["minutes"] <= 30:
        raise ValueError("End time must be 5-30 minutes.")
    if type(document["target"]) is not int or not loaded.starting_villagers <= document["target"] <= 100:
        raise ValueError("Invalid target villager count.")
    if type(document["auto"]) is not bool:
        raise ValueError("Invalid villager production setting.")
    simulate(steps, loaded, duration=1, villager_target=document["target"], auto_villagers=document["auto"])
    reset(normalize_rows(document["rows"]), document)


def clipboard_button(text):
    st.html(
        f"""
        <button id="copy-plan" type="button">Copy plan JSON</button>
        <span id="copy-status" aria-live="polite"></span>
        <style>
          body {{
            margin: 0;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
          }}
          #copy-plan {{
            width: 100%;
            border: 1px solid rgba(49, 51, 63, 0.2);
            border-radius: 6px;
            padding: 0.45rem 0.75rem;
            background: white;
            color: rgb(49, 51, 63);
            font-size: 0.95rem;
            cursor: pointer;
          }}
          #copy-plan:hover {{
            border-color: rgba(49, 51, 63, 0.45);
          }}
          #copy-status {{
            display: block;
            margin-top: 0.3rem;
            color: rgb(49, 51, 63);
            font-size: 0.8rem;
          }}
        </style>
        <script>
          const button = document.getElementById("copy-plan");
          const status = document.getElementById("copy-status");
          const payload = {json.dumps(text)};
          button.addEventListener("click", async () => {{
            try {{
              await navigator.clipboard.writeText(payload);
              status.textContent = "Copied.";
            }} catch (error) {{
              status.textContent = "Copy failed. Select the JSON below instead.";
            }}
          }});
        </script>
        """,
        unsafe_allow_javascript=True,
    )


version = st.session_state.planner_version
editor_revision = st.session_state.get("planner_editor_revision", 0)
defaults = st.session_state.planner_defaults
key = lambda name: f"planner_{version}_{name}"
base = Assumptions(**defaults.get("assumptions", {}))
STARTING_PLANS = ("Example opening", "18-villager opening", ARABIA_SCOUT_RUSH_CASTLE_DROP, "Empty plan")

with st.sidebar:
    st.subheader("Simulation")
    minutes = st.slider("End time (game minutes)", 5, 30, defaults.get("minutes", 22), key=key("minutes"))
    auto = st.checkbox("Keep creating villagers", defaults.get("auto", True), key=key("auto"))
    target = st.number_input("Stop at villager count", base.starting_villagers, 100,
                             max(base.starting_villagers, defaults.get("target", 30)), key=key("target"))
    st.caption("Unassigned new villagers gather sheep. One scout is included in starting population.")
    st.divider()
    preset = st.selectbox("Starting plan", STARTING_PLANS, key=key("preset"))
    if st.button("Load starting plan", use_container_width=True):
        if preset == "Example opening":
            reset(example_plan())
        elif preset == "18-villager opening":
            reset(opening_plan(), {"target": 18})
        elif preset == ARABIA_SCOUT_RUSH_CASTLE_DROP:
            document = arabia_scout_rush_castle_drop_document()
            reset(normalize_rows(document["rows"]), document)
        else:
            reset([])
        st.rerun()
    st.caption("Loading a plan replaces the current edits and assumptions.")
    pasted_plan = st.text_area("Paste plan JSON", height=140, key=key("paste_plan"), placeholder="{ ... }")
    if st.button("Import pasted plan", disabled=not pasted_plan.strip(), use_container_width=True):
        try:
            if len(pasted_plan.encode("utf-8")) > 1_000_000:
                raise ValueError("Plan JSON must be under 1 MB.")
            load_plan_document(json.loads(pasted_plan))
            st.rerun()
        except (ValueError, TypeError, KeyError, AttributeError, json.JSONDecodeError) as error:
            st.error(f"Could not import plan: {error}")

timeline_tab, plan_tab, advanced_tab = st.tabs(["Timeline", "Plan", "Advanced"])
pending_insertion = None

with plan_tab:
    st.subheader("Four actions, one plan")
    st.markdown(
        "**Assign** a job to villager numbers, **Build** with specified villagers, "
        "**Research** a technology, or **Train** a number of military units. "
        "Edit the table directly; insert a step at any position with the controls below."
    )
    st.info(
        "Every rule runs once. A trigger makes its action eligible; rows are evaluated in table order each second. "
        "Future research does not pause villagers. Triggered TC research saves resources once its age/building "
        "prerequisites are met; an existing villager finishes first."
    )
    st.caption(
        "Villagers: 1-6, 10 means villagers #1 through #6 and #10. Assignments can include unborn villagers; "
        "the latest assignment applies when they arrive. Or select From job, a source job, and a worker count / All. "
        "Job selections take available workers in villager-number order, including gatherers whose food ran out. "
        "Units applies only to Train; Build creates one building."
    )
    with st.expander("Trigger examples and selection help"):
        st.markdown(
            "| Trigger | Value | Meaning |\n|---|---|---|\n"
            "| Game time | `03:00` | At or after 3:00 |\n"
            "| Villager count | `18` | When villager #18 exists |\n"
            "| Resource available | `60 Wood` or `Can afford a farm` | When the bank reaches this amount |\n"
            "| Food depleted | `Sheep`, `Hunt`, or `Berries` | When that entire usable food pool runs out |\n"
            "| Step completed | `s3` or a custom ID | After that specific action completes |"
        )
        st.caption("For a farm transition: Resource available / Can afford a farm → Assign / Farm → From job / Wood / 1. "
                   "For depletion: Food depleted / Sheep → Assign / Wood → From job / Sheep / All. "
                   "IDs identify steps, so references survive row reordering. Update references if you rename/delete an ID.")
    notice = st.session_state.pop("planner_insert_notice", None)
    if notice:
        st.info(f"Inserted {notice}. Fill in its action and villagers in the table. Existing step IDs and references are preserved.")
    insertion_controls = st.container()
    columns = ["ID", "Trigger", "Value", "Action", "Target", "Selection", "Villagers", "From job", "Workers", "Count"]
    frame = pd.DataFrame(editor_rows(st.session_state.planner_rows), columns=columns)
    for name in columns[:-1]:
        frame[name] = frame[name].astype("str")
    frame["Count"] = frame["Count"].astype("Int64")
    edited = st.data_editor(
        frame, key=key("editor" if editor_revision == 0 else f"editor_{editor_revision}"), num_rows="dynamic", hide_index=True,
        use_container_width=True, height=490,
        column_config={
            "ID": st.column_config.TextColumn("ID", default="", help="Name this step for completion triggers. Blank uses s + row number."),
            "Trigger": st.column_config.SelectboxColumn(options=TRIGGERS, required=True, default="Game time"),
            "Value": st.column_config.TextColumn("Trigger value", required=True, default="00:00"),
            "Action": st.column_config.SelectboxColumn(options=ACTIONS, required=True, default="Assign"),
            "Target": st.column_config.SelectboxColumn(options=list(JOBS) + [k for k in ITEMS if k not in JOBS and k != "Villager"], required=True, default="Wood"),
            "Villagers": st.column_config.TextColumn("Villagers / builders", default="", help="Assign and Build only. Example: 1-6, 10"),
            "Selection": st.column_config.SelectboxColumn(options=SELECTIONS, required=True, default="Specific villagers"),
            "From job": st.column_config.SelectboxColumn(options=["", *JOBS], default=""),
            "Workers": st.column_config.TextColumn("Workers", default="1", help="From job only: a number or All. Busy/walking workers are excluded."),
            "Count": st.column_config.NumberColumn("Units", min_value=1, max_value=100, step=1, default=1),
        },
    )
    with insertion_controls:
        current_rows = edited.to_dict("records")

        def position_label(position):
            if position == len(current_rows):
                return "At end of plan"
            row = current_rows[position]
            return f"Before {row.get('ID') or f's{position + 1}'} — {row.get('Action', '')} {row.get('Target', '')}"

        location, insert = st.columns([5, 1], vertical_alignment="bottom")
        with location:
            position = st.selectbox("Insert new row", range(len(current_rows) + 1),
                                    format_func=position_label, key=key(f"insert_position_{editor_revision}"))
        with insert:
            if st.button("Insert row", use_container_width=True):
                try:
                    pending_insertion = insert_row(current_rows, position)
                except ValueError as error:
                    st.error(str(error))
        st.caption("Choose the step your new row should precede. You can also append using the table's blank final row.")
    st.caption("Farm assignments wait until the selected villagers exist, are free, and all needed farms are affordable. "
               "They keep their old jobs while waiting. Wood is paid when they switch, before later purchases. "
               "All means all available workers currently on the source job; it does not include future or busy villagers. "
               "Assign completes when the instruction is recorded (farm construction follows); use Build completion to wait for a building.")
    with st.expander("Available actions and costs"):
        st.dataframe(pd.DataFrame([
            {"Name": name, "Type": item["kind"], "Seconds": item["seconds"],
             "Cost": ", ".join(f"{v} {k}" for k, v in item["cost"].items()),
             "Producer": item["facility"] or "Villagers"}
            for name, item in ITEMS.items()
        ]), hide_index=True, use_container_width=True)

with advanced_tab:
    st.subheader("Adjust the assumptions")
    st.caption("Rates are effective resources per villager per game second, including normal walking and drop-offs. These are estimates, not raw game-file rates.")
    rate_cols = st.columns(4)
    rates = {}
    for i, job in enumerate(JOBS[:-1]):
        with rate_cols[i % 4]:
            rates[job] = st.number_input(f"{job} collection / second", 0., 2., float(base.rates[job]), .01, format="%.2f", key=key(f"rate_{job}"))
    st.markdown("**Food available to collect**")
    st.caption("Usable food after estimated decay. Sources are available from the start; scouting, luring, and animal travel are folded into your timing/rate assumptions. Depleted gatherers idle until reassigned.")
    supplies = {}
    for col, job in zip(st.columns(3), base.supplies):
        with col:
            supplies[job] = st.number_input(f"{job} food pool", 0., 10000., float(base.supplies[job]), 25., key=key(f"supply_{job}"))
    st.markdown("**Time and farms**")
    c1, c2, c3 = st.columns(3)
    with c1:
        villager_seconds = st.number_input("Villager creation (seconds)", 1, 300, base.villager_seconds, key=key("villager_seconds"))
        walking = st.number_input("Job-change / building travel (seconds)", 0, 120, base.walking_seconds, key=key("walking"))
    with c2:
        construction = st.number_input("Construction time multiplier", .1, 5., float(base.construction_multiplier), .1, key=key("construction"))
        farm_food = st.number_input("Food per farm before Horse Collar", 1., 1000., float(base.farm_food), 25., key=key("farm_food"))
    with c3:
        farm_wood = st.number_input("Wood per farm / reseed", 1., 500., float(base.farm_wood), 5., key=key("farm_wood"))
        reseed = st.checkbox("Automatically reseed depleted farms", base.reseed, key=key("reseed"))
    st.markdown("**Starting state**")
    starting = {}
    for col, resource in zip(st.columns(4), RESOURCES):
        with col:
            starting[resource] = st.number_input(f"Starting {resource}", 0., 10000., float(base.starting_resources[resource]), 25., key=key(f"start_{resource}"))
    c1, c2 = st.columns(2)
    with c1:
        initial_villagers = st.number_input("Starting villagers", 1, 100, base.starting_villagers, key=key("initial_villagers"))
    with c2:
        initial_houses = st.number_input("Already completed houses", 0, 39, base.starting_houses, key=key("initial_houses"))
    st.caption(
        "The Town Center provides 5 population capacity. Building time uses 3 × base time / (builders + 2), "
        "rounded up to a second; outward travel is included in the building bar, and return travel is shown separately. "
        "Food is banked continuously. Camps satisfy prerequisites but do not change effective rates. "
        "Wood, gold, and stone supplies are unlimited in this first version. Farms retain their food while unworked."
    )
    st.caption(
        "Double-Bit Axe multiplies wood income by 1.20; Gold Mining multiplies gold income by 1.15. "
        "Horse Collar adds 75 food to farms planted after completion. No civilization bonuses, "
        "combat losses, market trading, wheelbarrow, map pathfinding, or multiple Town Centers are modeled."
    )
    st.markdown(f"[Cost and duration source]({RULES['source']}) · pinned revision `{RULES['revision'][:8]}`")

a = Assumptions(rates=rates, supplies=supplies, starting_resources=starting,
                starting_villagers=initial_villagers, starting_houses=initial_houses,
                villager_seconds=villager_seconds, walking_seconds=walking,
                construction_multiplier=construction, farm_food=farm_food, farm_wood=farm_wood, reseed=reseed)

if pending_insertion is not None:
    # Wait until the Advanced widgets have rendered before rerunning; otherwise
    # Streamlit cleans up their state and restores the default assumptions.
    updated_rows, inserted_id = pending_insertion
    st.session_state.planner_rows = updated_rows
    st.session_state.planner_editor_revision = editor_revision + 1
    st.session_state.planner_insert_notice = inserted_id
    st.rerun()


@st.cache_data(show_spinner=False, max_entries=12)
def run(rows, assumptions, seconds, limit, produce):
    return simulate(steps_from_rows(rows), Assumptions(**assumptions), seconds, limit, produce)


rows = edited.to_dict("records")
try:
    result = run(rows, asdict(a), minutes * 60, target, auto)
except (ValueError, TypeError) as error:
    with timeline_tab:
        st.error(str(error))
        st.info("Correct the plan or Advanced assumptions to update the timeline.")
    st.stop()

document = dict(version=2, rows=normalize_rows(rows), assumptions=asdict(a), minutes=minutes, target=target, auto=auto,
                rules_revision=RULES["revision"])
with st.sidebar:
    plan_json = json.dumps(document, indent=2)
    st.subheader("Share")
    clipboard_button(plan_json)
    with st.expander("Plan JSON"):
        st.code(plan_json, language="json")

snapshots = pd.DataFrame(result.snapshots)
with timeline_tab:
    final = result.snapshots[-1]
    metrics = st.columns(4)
    metrics[0].metric("Feudal reached", clock(result.milestones["Feudal Age"]) if "Feudal Age" in result.milestones else "—")
    metrics[1].metric("Castle reached", clock(result.milestones["Castle Age"]) if "Castle Age" in result.milestones else "—")
    metrics[2].metric(f"Villagers at {clock(minutes * 60)}", final["Villagers"])
    metrics[3].metric("Military (includes starting scout)", final["Military"])
    waiting = [s for s in result.steps if s["Status"] in ("Waiting", "In progress")]
    if waiting:
        st.warning(f"{len(waiting)} plan step(s) unfinished at the end. See Step results for the causes.")
    dormant = [s for s in result.steps if s["Status"] == "Awaiting trigger"]
    if dormant:
        st.info(f"{len(dormant)} step(s) never reached their trigger. See Step results for the conditions.")
    st.caption("The example is a demonstration, not a validated competitive opening. Edits recalculate automatically.")
    selected = st.slider("Inspect game time", 0, minutes * 60, min(600, minutes * 60), format="%d seconds", key=key("inspect"))
    at = result.snapshots[selected]
    st.markdown(f"**At {clock(selected)} · {at['Age']} Age · population {at['Population']}/{at['Capacity']} · TC: {at['TC']}**")
    for col, resource in zip(st.columns(4), RESOURCES):
        col.metric(resource.title(), f"{at[resource.title()]:,.0f}", f"{at[resource.title() + ' / min']:,.0f} / min", delta_color="off")

    grouped_villagers = {
        resource: sum(at[f"V {job}"] for job in jobs)
        for resource, jobs in RESOURCE_GROUPS.items()
    }
    tuple_text = ", ".join(f"{resource.lower()}: {count}" for resource, count in grouped_villagers.items())
    st.markdown(f"**Villager assignment tuple** `({tuple_text})`")
    assignment_frame = pd.DataFrame([
        {
            "Resource": resource,
            "Villagers": count,
            "Sources": ", ".join(f"{job} {at[f'V {job}']}" for job in source_jobs if at[f"V {job}"]),
        }
        for resource, source_jobs in RESOURCE_GROUPS.items()
        for count in [grouped_villagers[resource]]
    ])
    bars = alt.Chart(assignment_frame).mark_bar(cornerRadius=2).encode(
        x=alt.X("Villagers:Q", title="Villagers", scale=alt.Scale(domain=[0, max(1, max(grouped_villagers.values()))])),
        y=alt.Y("Resource:N", sort=["Food", "Wood", "Gold", "Stone"], title=None),
        color=alt.Color("Resource:N", scale=alt.Scale(
            domain=["Food", "Wood", "Gold", "Stone"],
            range=[COLORS["Hunt"], COLORS["Wood"], COLORS["Gold"], COLORS["Stone"]],
        ), legend=None),
        tooltip=["Resource:N", "Villagers:Q", "Sources:N"],
    )
    labels = bars.mark_text(align="left", baseline="middle", dx=4).encode(text="Villagers:Q", color=alt.value("#263238"))
    st.altair_chart((bars + labels).properties(height=120), use_container_width=True)

    # Charts use numeric game seconds, never wall-clock datetimes.
    def marker():
        return alt.Chart(pd.DataFrame({"Second": [selected]})).mark_rule(color="#e5b54c", strokeDash=[4, 4]).encode(x="Second:Q")

    def milestone_rules():
        values = [{"Second": t, "Age": name} for name, t in result.milestones.items()]
        return alt.Chart(pd.DataFrame(values, columns=["Second", "Age"])).mark_rule(color="#8b75be", strokeDash=[2, 3]).encode(x="Second:Q", tooltip=["Age:N", "Second:Q"])

    st.markdown("**Resource balances**")
    stocks = snapshots[["Second", "Time", "Food", "Wood", "Gold", "Stone"]]
    line = alt.Chart(stocks).transform_fold(["Food", "Wood", "Gold", "Stone"], as_=["Resource", "Amount"]).mark_line().encode(
        x=alt.X("Second:Q", axis=TIME_AXIS, scale=alt.Scale(domain=[0, minutes * 60], nice=False)),
        y=alt.Y("Amount:Q", title="Banked resources"),
        color=alt.Color("Resource:N", scale=alt.Scale(domain=["Food", "Wood", "Gold", "Stone"], range=[COLORS["Hunt"], COLORS["Wood"], COLORS["Gold"], COLORS["Stone"]])),
        tooltip=["Time:N", "Resource:N", alt.Tooltip("Amount:Q", format=".1f")],
    )
    st.altair_chart((line + marker() + milestone_rules()).properties(height=240), use_container_width=True)

    st.markdown("**Production and construction**")
    st.caption("Gray bars await a trigger; pink bars are triggered but blocked. Gold diamonds mark trigger times. "
               "Hover for details. Dashed purple lines mark age completion; the gold line marks the inspection time.")

    def gantt(bars, height, show_triggers=False):
        data = pd.DataFrame(bars)
        if data.empty:
            st.info("No timeline activities in this view.")
            return
        data["From"] = data.Start.map(clock)
        data["To"] = data.End.map(clock)
        # Inline values avoid Altair's 5000-row transformer limit for long plans.
        chart = alt.Chart(alt.Data(values=data.to_dict("records"))).mark_bar(cornerRadius=2).encode(
            x=alt.X("Start:Q", axis=TIME_AXIS, scale=alt.Scale(domain=[0, minutes * 60], nice=False)), x2="End:Q",
            y=alt.Y("Lane:N", sort=list(dict.fromkeys(data.Lane)), title=None),
            color=alt.Color("Category:N", scale=alt.Scale(domain=[c for c in COLORS if c in set(data.Category)], range=[v for c, v in COLORS.items() if c in set(data.Category)]), legend=alt.Legend(title=None, orient="bottom", columns=7)),
            tooltip=["Lane:N", "Activity:N", "From:N", "To:N"],
        )
        layers = chart + marker() + milestone_rules()
        if show_triggers and result.triggers:
            points = alt.Chart(pd.DataFrame(result.triggers)).mark_point(shape="diamond", filled=True, color="#ffd166", size=65).encode(
                x="Second:Q", y=alt.Y("Lane:N", sort=list(dict.fromkeys(data.Lane)), title=None),
                tooltip=["Lane:N", "Trigger:N", "Time:N"],
            )
            layers += points
        st.altair_chart(layers.properties(height=height), use_container_width=True)

    overview = [bar for bar in result.timeline if bar["Group"] in ("Production", "Plan")]
    overview.sort(key=lambda b: (b["Group"] != "Production", b["Lane"], b["Start"]))
    gantt(overview, max(160, len({b["Lane"] for b in overview}) * 24), show_triggers=True)

    st.markdown("**Villager jobs**")
    jobs = [*JOBS, "Building", "Walking"]
    allocation = snapshots[["Second", "Time", *[f"V {j}" for j in jobs]]].rename(columns={f"V {j}": j for j in jobs})
    area = alt.Chart(allocation).transform_fold(jobs, as_=["Job", "Villagers"]).mark_area(interpolate="step-after").encode(
        x=alt.X("Second:Q", axis=TIME_AXIS, scale=alt.Scale(domain=[0, minutes * 60], nice=False)),
        y=alt.Y("Villagers:Q", title="Villagers", stack="zero"),
        color=alt.Color("Job:N", scale=alt.Scale(domain=jobs, range=[COLORS[j] for j in jobs]), legend=alt.Legend(orient="bottom", title=None)),
        tooltip=["Time:N", "Job:N", "Villagers:Q"],
    )
    st.altair_chart((area + marker()).properties(height=230), use_container_width=True)
    with st.expander("Inspect individual villagers", expanded=True):
        first, last = st.slider("Villager numbers shown", 1, max(2, final["Villagers"]), (1, min(20, final["Villagers"])), key=key("vill_range"))
        bars = [b for b in result.timeline if b["Group"] == "Villagers" and first <= int(b["Lane"].split()[-1]) <= last]
        bars.sort(key=lambda b: (b["Lane"], b["Start"]))
        gantt(bars, max(100, (last - first + 1) * 23))

    with st.expander(f"Economy details at {clock(selected)}"):
        c1, c2 = st.columns(2)
        c1.dataframe(pd.DataFrame([{"Job": j, "Villagers": at[f"V {j}"]} for j in jobs]), hide_index=True)
        c2.write({"Buildings": at["Buildings"], "Units": at["Units"], "Technologies": at["Technologies"],
                  "Natural food remaining": {j: round(at[f"Remaining {j}"], 1) for j in a.supplies}})
    parsed_steps = steps_from_rows(rows)
    st.markdown("**Simple summary**")
    summary_frame = pd.DataFrame(summarize_build(parsed_steps, result.steps))
    st.dataframe(summary_frame, hide_index=True, use_container_width=True)
    st.caption("Repeated adjacent rows are collapsed after simulation, so farm chains, house chains, and similar actions read like build-order notes.")
    st.markdown("**Step results**")
    st.dataframe(pd.DataFrame(result.steps), hide_index=True, use_container_width=True)
    st.caption("Wait counts only seconds blocked after triggering; dormant time is separate. Unit batches can wait between units. "
               "Triggers latch once: a resource threshold reached while builders are busy remains triggered, but purchases still require money at execution. "
               "Assign rows complete when the instruction is recorded; non-farm assignments can include future villagers.")
    with st.expander("Event log and per-second data"):
        st.dataframe(pd.DataFrame(result.events), hide_index=True, use_container_width=True)
        export = snapshots.drop(columns=["Buildings", "Units", "Technologies"])
        st.download_button("Download per-second economy CSV", export.to_csv(index=False), "aoe2-economy.csv", "text/csv")
        st.download_button("Download event log CSV", pd.DataFrame(result.events).to_csv(index=False), "aoe2-events.csv", "text/csv")
