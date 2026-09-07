# AoE2 Build Planner

Run from the repository root:

```sh
.venv/bin/python -m streamlit run build_planner/app.py
```

The **AoE2 Build Planner** VS Code launch configuration does the same thing.
For Streamlit Community Cloud, select this repository and `build_planner/app.py`
as the main file. Root `requirements.txt` supplies its dependencies. Rules are
local; the app does not fetch game data at runtime.

## Planning

The Timeline tab opens with an editable demonstration. The sidebar can also load
the 18-villager opening, Arabia scout rush castle drop, or an empty plan. In
Plan, edit the table or use the blank final row to add a step.

To insert between existing steps, use **Insert new row** above the table, choose
the step to insert before (or **At end of plan**), and click **Insert row**. Fill
in the new row's action and villager selection. Your current table edits,
assumptions, and simulation settings are retained. Existing IDs and completion
references stay unchanged; the new row receives a unique `step-N` ID that you can
rename. Insertion also works while the plan contains incomplete or invalid rows.

Four actions are available:

- **Assign:** give specified villager numbers a job. `1-6, 10` includes villagers
  1 through 6 and villager 10. Future villagers remember their latest assignment.
  Other new villagers default to sheep. Reassignment during construction updates
  the job to resume after construction; it does not cancel the building. Farm
  assignments instead wait for those villagers to exist and be available.
- **Build:** construct one building using the specified villagers. The row waits
  until all those villagers exist and are available. Builders return to their
  assigned job afterward.
- **Research:** research Loom, an age, supported economy technologies, or Feudal
  Age Blacksmith upgrades.
- **Train:** produce the requested number of military units, one at a time.

Each row has a **Trigger** and **Value**:

| Trigger | Example value | Fires when |
| --- | --- | --- |
| Game time | `03:00` | Game time reaches 3:00 |
| Villager count | `18` | Villager #18 exists; the scout is excluded |
| Resource available | `60 Wood` | Banked wood reaches 60 |
| Resource available | `Can afford a farm` | Banked wood reaches the Advanced farm cost |
| Food depleted | `Sheep` | The entire usable sheep pool is exhausted |
| Step completed | `house-c` | The action with ID `house-c` completes |

IDs identify a specific row even when several buildings have the same name.
Give new steps descriptive IDs, or leave blank for `s` plus the row number.
Saved plans include explicit IDs. References survive reordering; renaming or
deleting a referenced ID requires updating its dependents. Missing references,
self-references, and cycles are rejected before simulation.

Rules run once. Each second the simulator visits rows in table order, checks
unfired triggers, and attempts triggered actions. Independent rows can proceed
while another row waits. Triggers latch when first satisfied; resource triggers
remain fired even if a later purchase lowers the balance, but an action must
still afford its costs when it actually executes. A higher-priority purchase can
consume resources before a lower row's threshold fires. Waiting rows reserve no
resources or builders. Eligible producer orders reserve their producer type in
table order; dormant rules and missing age/building prerequisites do not reserve
production. Each building has one active production/research slot. Unit batches
queue only the next unit and pay when it starts.

For Assign and Build, choose **Specific villagers** or **From job**. With From
job, choose a source and enter a number or `All` in Workers. The simulator picks
available workers in villager-number order. Workers gathering a depleted source
still belong to that source job. Busy or walking workers are excluded. `All`
means the available group at execution, not future villagers or busy workers;
an empty group waits rather than consuming the rule. A numeric selection waits
until enough workers are available. Selection happens at execution, so no worker
is reserved while a purchase waits for money.

The sidebar can continually train villagers up to a target. Once a TC research
trigger fires and age/building prerequisites are satisfied, automatic training
pauses to save for that research. A dormant age-up instruction does not pause
villagers. A villager
already in production finishes first. Houses must be explicitly planned. The
starting scout consumes one population slot and is counted in military totals.

Farm assignment waits until all selected workers exist, are available, and all
needed plots can be paid for together. They keep their old jobs while waiting.
When the action executes it pays for each needed plot immediately, before later
rows or automatic production can spend that wood. Travel and construction then
occupy those workers. A reusable personal plot costs no extra wood. Each farmer
retains that plot when temporarily assigned elsewhere. Depleted farms reseed if
enabled and affordable. Natural food depletion leaves villagers idle until a
subsequent assignment. Food pools are estimated usable food, after decay.

Examples:

- `Resource available / Can afford a farm → Assign / Farm → From job / Wood / 1`.
- `Food depleted / Sheep → Assign / Wood → From job / Sheep / All`.
- `Villager count / 18 → Research / Feudal Age`.

The **18-villager opening** preset contains the two starting houses, assignments
for villagers 4–18, the hunt switch at villager #9, a Mill after villager #12's
House, Feudal after #18, food depletion transitions, and one farm after Feudal.
It is a demonstration under adjustable economic assumptions, not a calibrated
competitive build. Repetition and combined conditions are outside this version.

Use the sidebar's **Copy plan JSON** button and **Paste plan JSON** box to share
or preserve both a plan and all assumptions. CSV exports include every second's
resources, gathered/spent totals, jobs, and event history. Copied plans record
the rules revision; importing uses the currently bundled rules. New plans use
format version 2. Version 1 time-based plans are accepted and converted to Game
time triggers. The dashboard also migrates unsaved legacy table edits when an
already-open session reruns the updated app.

## Reading the timeline

- Resource lines show banked stockpiles after that second's orders have been paid.
- The inspection slider shows resources, income, buildings, jobs, and the
  four-resource villager tuple at a chosen second.
- Production/construction bars distinguish gray **Awaiting trigger** time from
  pink triggered-but-blocked time. Gold diamonds mark actual trigger times.
  Assignment rows and the event log identify selected villagers. The TC includes
  idle reasons.
- The stacked job chart and individual villager bars expose travel, building,
  gathering, and depletion. Hover for the activity and exact interval.
- Step results show trigger condition, trigger time, actual start, completion,
  selected villagers, and total blocked seconds after triggering.
  Batch waits include producer-busy time between units. Assign completes when the
  instruction is recorded, including non-farm assignments for villagers not yet
  born. A Farm assignment completes when wood is paid and work starts, not when
  the farm finishes. Use Build completion triggers to wait for a constructed building.

## Simulation contract

`simulate()` is independent of Streamlit. It advances in fixed one-second steps:

1. Finish tasks whose completion time equals this boundary.
2. Check triggers and attempt actions in table order. A completion later in the
   same pass can activate an earlier dependent row on the next second.
3. Attempt automatic villager production.
4. Attempt farm construction/reseeding in villager-number order.
5. Record the state and activities, then collect resources over `[t, t + 1)`.

The final boundary processes completions and records a snapshot but starts no new
orders and gathers nothing. Production reserves population slots at start.
Resources retain floating-point precision internally; only display values round.
Construction takes `ceil(base_seconds * multiplier * 3 / (builders + 2))` plus
outward travel. The construction bar includes that travel; return travel has its
own worker bar. New non-sheep assignments use the configurable job-change delay.
All starting villagers initially gather sheep, subject to time-zero assignments.

Effective gathering rates include ordinary walking and drop-offs; special
reassignments and building trips add the explicit delay. Natural food sources are
available from the start, with no luring/pathfinding simulation. Camps count for
prerequisites but do not change rates. Natural pools cap the last second's income;
wood, gold, and stone are unlimited. Farms use continuous food generation with no
separate carry cycle or decay while unworked. Horse Collar adds 75 food to newly
planted/reseeded farms, Double-Bit Axe multiplies effective wood income by 1.20,
and Gold Mining multiplies gold income by 1.15, on completion.

This version models a generic civilization, one TC, common land buildings, and a
small unit/technology roster through early Castle. It excludes civilization
bonuses, combat/deaths, market trading, fishing, Wheelbarrow, and map geometry.
It is an economic planning estimate, not a prediction of a played match.

Costs and durations in `rules.json` were extracted from the repository's cached
[aoe2techtree data](https://github.com/SiegeEngineers/aoe2techtree/blob/b9d494df6921d4080df69b22f9dbb7a4d1dcd9f0/data/data.json).
Collection rates and usable food pools are explicitly adjustable assumptions.

Run planner tests with:

```sh
.venv/bin/python -m pytest tests/test_build_planner.py tests/test_build_planner_app.py
```
