"""Streamlit app for manually exploring deterministic civ composition matchups."""

from __future__ import annotations

from typing import Mapping

import streamlit as st

from composition_data import (
    CompositionDataset,
    ResolvedCompositionUnit,
    get_composition_dataset,
    resolve_civilization_unit,
)
from composition_matchups import ResolvedUnitGroup, assign_targets, resolve_composition
from deterministic_simulation import DeterministicBattleResult, simulate_composition_battle
from group_combat import EngagementParameters


st.set_page_config(page_title="AoE2 Matchup Lab", page_icon=":crossed_swords:", layout="wide")
SIDE_LABELS = {"side_a": "Side A", "side_b": "Side B"}
SIDE_A_COLORS = ["#1d4ed8", "#60a5fa", "#93c5fd", "#172554"]
SIDE_B_COLORS = ["#b91c1c", "#f87171", "#fecaca", "#450a0a"]
RESOURCE_COLORS = {
    "Food": "#e85d75",
    "Wood": "#8b5a2b",
    "Gold": "#d4a017",
    "Stone": "#8b949e",
}

st.markdown(
    """
    <style>
    .block-container {max-width: 1500px; padding-top: 1.6rem; padding-bottom: 3rem;}
    h1, h2, h3 {letter-spacing: 0;}
    .subtle {color: #6b7280; font-size: .9rem;}
    .event-line {
        border-left: 3px solid #607d8b;
        padding: .45rem .8rem;
        margin: .35rem 0;
        background: rgba(96, 125, 139, .07);
    }
    .event-line b {font-weight: 750;}
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_resource
def composition_dataset() -> CompositionDataset:
    return get_composition_dataset()


def format_number(value: float) -> str:
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return f"{value:.2f}".rstrip("0").rstrip(".")


def unit_label(unit: ResolvedCompositionUnit) -> str:
    return unit.combat.name


def profile_label(data: CompositionDataset, civilization_id: str, profile_id: str) -> str:
    unit = resolve_civilization_unit(civilization_id, profile_id, composition_data=data)
    return unit_label(unit)


def default_profile(options: list[str], preferred: str, fallback_index: int = 0) -> int:
    if preferred in options:
        return options.index(preferred)
    return min(fallback_index, len(options) - 1)


def composition_controls(
    side_key: str,
    title: str,
    data: CompositionDataset,
    default_civ: str,
    preferred_units: tuple[str, str],
) -> tuple[str, dict[str, float]]:
    with st.container(border=True):
        st.subheader(title)
        civ_ids = list(data.civilizations)
        civilization_id = st.selectbox(
            "Civilization",
            civ_ids,
            index=civ_ids.index(default_civ) if default_civ in civ_ids else 0,
            format_func=lambda item: data.civilizations[item].name,
            key=f"{side_key}_civilization",
        )
        group_count = st.segmented_control(
            "Unit groups",
            [1, 2],
            default=2,
            key=f"{side_key}_group_count",
        )
        options = list(data.civilizations[civilization_id].unit_profile_ids)
        counts: dict[str, float] = {}
        chosen: list[str] = []
        for index in range(int(group_count)):
            available = [option for option in options if option not in chosen] or options
            preferred = preferred_units[index] if index < len(preferred_units) else available[0]
            selected = st.selectbox(
                f"Unit {index + 1}",
                available,
                index=default_profile(available, preferred),
                format_func=lambda item, civ=civilization_id: profile_label(data, civ, item),
                key=f"{side_key}_unit_{index}",
            )
            chosen.append(selected)
            count = st.number_input(
                f"{profile_label(data, civilization_id, selected)} count",
                min_value=0.1,
                value=8.0 if index == 0 else 4.0,
                step=1.0,
                key=f"{side_key}_count_{index}",
            )
            counts[selected] = counts.get(selected, 0.0) + float(count)
        resource_totals = {row["Resource"]: row["Cost"] for row in resource_breakdown_rows(
            resolve_composition(civilization_id, counts, composition_data=data)
        )}
        resource_columns = st.columns(4)
        for index, resource in enumerate(("Food", "Wood", "Gold", "Stone")):
            resource_columns[index].metric(resource, format_number(resource_totals.get(resource, 0.0)))
        return civilization_id, counts


def unit_stats_rows(groups: tuple[ResolvedUnitGroup, ...]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for group in groups:
        unit = group.unit
        rows.append(
            {
                "Unit": unit.name,
                "Count": round(group.count, 2),
                "HP each": round(unit.hp, 2),
                "Attack": round(unit.combat.main_attack, 2),
                "Armor": f"{format_number(unit.combat.melee_armor)}/{format_number(unit.combat.pierce_armor)}",
                "Range": round(unit.range, 2),
                "Speed": round(unit.speed, 2),
                "Reload": round(unit.reload_time, 2),
                "Accuracy": f"{unit.accuracy * 100:.0f}%",
            }
        )
    return rows


def render_unit_stats(title: str, groups: tuple[ResolvedUnitGroup, ...]) -> None:
    st.markdown(f"#### {title}")
    st.dataframe(unit_stats_rows(groups), hide_index=True, use_container_width=True)


def resource_breakdown_rows(groups: tuple[ResolvedUnitGroup, ...]) -> list[dict[str, object]]:
    totals = {
        "Food": 0.0,
        "Wood": 0.0,
        "Gold": 0.0,
        "Stone": 0.0,
    }
    for group in groups:
        costs = group.unit.combat.costs
        totals["Food"] += group.count * costs.food
        totals["Wood"] += group.count * costs.wood
        totals["Gold"] += group.count * costs.gold
        totals["Stone"] += group.count * costs.stone
    return [
        {"Resource": resource, "Cost": amount}
        for resource, amount in totals.items()
        if amount > 0
    ]


def render_resource_pie(
    title: str,
    groups: tuple[ResolvedUnitGroup, ...],
) -> None:
    st.markdown(f"#### {title}")
    rows = resource_breakdown_rows(groups)
    st.vega_lite_chart(
        {
            "data": {"values": rows},
            "mark": {"type": "arc", "innerRadius": 45, "tooltip": True},
            "encoding": {
                "theta": {"field": "Cost", "type": "quantitative", "stack": True},
                "color": {
                    "field": "Resource",
                    "type": "nominal",
                    "scale": {
                        "domain": ["Food", "Wood", "Gold", "Stone"],
                        "range": [
                            RESOURCE_COLORS["Food"],
                            RESOURCE_COLORS["Wood"],
                            RESOURCE_COLORS["Gold"],
                            RESOURCE_COLORS["Stone"],
                        ],
                    },
                    "legend": {"orient": "bottom", "title": None},
                },
                "tooltip": [
                    {"field": "Resource", "type": "nominal"},
                    {"field": "Cost", "type": "quantitative", "format": ".1f"},
                ],
            },
            "height": 240,
        },
        use_container_width=True,
    )


def assignment_map(assignments) -> dict[str, str]:
    return {
        assignment.attacker.unit_profile_id: assignment.target.unit_profile_id
        for assignment in assignments
    }


def targeting_controls(
    side_key: str,
    title: str,
    attackers: tuple[ResolvedUnitGroup, ...],
    defenders: tuple[ResolvedUnitGroup, ...],
    parameters: EngagementParameters,
) -> dict[str, str]:
    recommended = assignment_map(assign_targets(attackers, defenders, parameters))
    defender_ids = [defender.unit_profile_id for defender in defenders]
    defender_by_id = {defender.unit_profile_id: defender for defender in defenders}
    overrides: dict[str, str] = {}
    with st.container(border=True):
        st.subheader(title)
        for attacker in attackers:
            recommended_target = recommended[attacker.unit_profile_id]
            selected = st.selectbox(
                f"{attacker.unit.name} target",
                defender_ids,
                index=defender_ids.index(recommended_target),
                format_func=lambda item: unit_label(defender_by_id[item].unit),
                key=f"{side_key}_target_{attacker.unit_profile_id}",
                help=f"Recommended: {unit_label(defender_by_id[recommended_target].unit)}",
            )
            overrides[attacker.unit_profile_id] = selected
    return overrides


def group_resource_value(group: ResolvedUnitGroup) -> float:
    return group.count * group.unit.combat.costs.total


def group_population(group: ResolvedUnitGroup) -> float:
    return group.count * group.unit.tactical.population


def total_resource_value(groups: tuple[ResolvedUnitGroup, ...]) -> float:
    return sum(group_resource_value(group) for group in groups)


def total_population(groups: tuple[ResolvedUnitGroup, ...]) -> float:
    return sum(group_population(group) for group in groups)


def count_summary(groups: tuple[ResolvedUnitGroup, ...]) -> str:
    if not groups:
        return "none"
    return ", ".join(f"{format_number(group.count)} {group.unit.name}" for group in groups)


def target_summary(assignments) -> str:
    return "; ".join(
        f"{assignment.attacker.unit.name} -> {assignment.target.unit.name}"
        for assignment in assignments
    )


def side_label(value: str | None) -> str:
    if value is None:
        return "-"
    return SIDE_LABELS.get(value, value)


def eliminated_label(value: str) -> str:
    side, _, unit_profile_id = value.partition(":")
    return f"{side_label(side)} {unit_profile_id.replace('_', ' ')}"


def side_timeline_points(
    result: DeterministicBattleResult,
    initial_groups: tuple[ResolvedUnitGroup, ...],
    side_name: str,
) -> list[tuple[float, Mapping[str, float]]]:
    points: list[tuple[float, Mapping[str, float]]] = [
        (0.0, {group.unit_profile_id: group.count for group in initial_groups})
    ]
    for period in result.periods:
        counts = period.side_a_end_counts if side_name == "side_a" else period.side_b_end_counts
        points.append((period.end_time, counts))
    return points


def timeline_count_rows(
    result: DeterministicBattleResult,
    initial_a: tuple[ResolvedUnitGroup, ...],
    initial_b: tuple[ResolvedUnitGroup, ...],
) -> list[dict[str, object]]:
    side_configs = (
        ("side_a", "Side A", initial_a),
        ("side_b", "Side B", initial_b),
    )

    rows: list[dict[str, object]] = []
    for side_name, side_label_text, groups in side_configs:
        unit_names = {group.unit_profile_id: group.unit.name for group in groups}
        for time_value, counts in side_timeline_points(result, groups, side_name):
            for unit_profile_id, unit_name in unit_names.items():
                rows.append(
                    {
                        "Time": time_value,
                        "Side": side_label_text,
                        "Unit": unit_name,
                        "Series": f"{side_label_text} - {unit_name}",
                        "Count": counts.get(unit_profile_id, 0.0),
                    }
                )
    return rows


def render_count_timeline(
    result: DeterministicBattleResult,
    initial_a: tuple[ResolvedUnitGroup, ...],
    initial_b: tuple[ResolvedUnitGroup, ...],
) -> None:
    st.markdown("### Unit Counts Over Time")
    rows = timeline_count_rows(result, initial_a, initial_b)
    series = list(dict.fromkeys(row["Series"] for row in rows))
    color_range = (
        SIDE_A_COLORS[: len(initial_a)]
        + SIDE_B_COLORS[: len(initial_b)]
    )
    st.vega_lite_chart(
        {
            "data": {"values": rows},
            "mark": {"type": "area", "interpolate": "linear"},
            "encoding": {
                "x": {
                    "field": "Time",
                    "type": "quantitative",
                    "title": "Time (s)",
                },
                "y": {
                    "field": "Count",
                    "type": "quantitative",
                    "stack": "zero",
                    "title": "Units",
                },
                "color": {
                    "field": "Series",
                    "type": "nominal",
                    "scale": {"domain": series, "range": color_range},
                    "legend": {"orient": "bottom", "title": None},
                },
                "order": {"field": "Series", "type": "nominal"},
                "tooltip": [
                    {"field": "Time", "type": "quantitative", "format": ".2f"},
                    {"field": "Side", "type": "nominal"},
                    {"field": "Unit", "type": "nominal"},
                    {"field": "Count", "type": "quantitative", "format": ".2f"},
                ],
            },
            "height": 260,
        },
        use_container_width=True,
    )


def result_signature(
    side_a_civ: str,
    side_a_counts: Mapping[str, float],
    side_b_civ: str,
    side_b_counts: Mapping[str, float],
    side_a_targets: Mapping[str, str],
    side_b_targets: Mapping[str, str],
    parameters: EngagementParameters,
    max_periods: int,
) -> tuple[object, ...]:
    return (
        side_a_civ,
        tuple(sorted(side_a_counts.items())),
        side_b_civ,
        tuple(sorted(side_b_counts.items())),
        tuple(sorted(side_a_targets.items())),
        tuple(sorted(side_b_targets.items())),
        parameters.closing_speed_multiplier,
        parameters.starting_separation,
        max_periods,
    )


def render_timeline(result: DeterministicBattleResult) -> None:
    st.markdown("### Key Events")
    if not result.periods:
        st.info("No combat periods were simulated.")
        return
    for period in result.periods:
        started = (
            ", ".join(eliminated_label(group) for group in period.started_groups)
            if period.started_groups
            else "none"
        )
        eliminated = (
            ", ".join(eliminated_label(group) for group in period.eliminated_groups)
            if period.eliminated_groups
            else "none"
        )
        st.markdown(
            f"""
            <div class="event-line">
              <b>Period {period.index}</b> | {period.start_time:.2f}s -> {period.end_time:.2f}s
              <br><span class="subtle">Started attacking: {started}</span>
              <br><span class="subtle">Eliminated: {eliminated}</span>
              <br><span class="subtle">Side A: {target_summary(period.assignments_from_a)}</span>
              <br><span class="subtle">Side B: {target_summary(period.assignments_from_b)}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )


def render_result_summary(
    result: DeterministicBattleResult,
    initial_a: tuple[ResolvedUnitGroup, ...],
    initial_b: tuple[ResolvedUnitGroup, ...],
) -> None:
    render_count_timeline(result, initial_a, initial_b)
    render_timeline(result)

    st.markdown("### Summary Statistics")
    initial_a_value = total_resource_value(initial_a)
    initial_b_value = total_resource_value(initial_b)
    final_a_value = total_resource_value(result.side_a_remaining)
    final_b_value = total_resource_value(result.side_b_remaining)
    stat_cols = st.columns(4)
    stat_cols[0].metric("Side A value lost", format_number(initial_a_value - final_a_value))
    stat_cols[1].metric("Side B value lost", format_number(initial_b_value - final_b_value))
    stat_cols[2].metric("Side A final pop", format_number(total_population(result.side_a_remaining)))
    stat_cols[3].metric("Side B final pop", format_number(total_population(result.side_b_remaining)))


data = composition_dataset()
st.title("AoE2 Matchup Lab")
st.markdown(
    f'<p class="subtle">Manual deterministic composition battles | dataset snapshot {data.snapshot_date}</p>',
    unsafe_allow_html=True,
)

with st.sidebar:
    st.header("Engagement Model")
    closing_speed_multiplier = st.slider("Opening closing speed", 0.25, 2.0, 1.0, 0.05)
    starting_separation = st.slider("Opening separation", 10.0, 80.0, 40.0, 1.0)
    max_periods = st.number_input("Max periods", min_value=1, max_value=200, value=100, step=1)

parameters = EngagementParameters(
    closing_speed_multiplier=closing_speed_multiplier,
    starting_separation=starting_separation,
)

manual_tab = st.tabs(["Manual Matchup"])[0]

with manual_tab:
    left, right = st.columns(2, gap="large")
    with left:
        side_a_civ, side_a_counts = composition_controls(
            "side_a",
            "Side A",
            data,
            "franks",
            ("paladin", "elite_throwing_axeman"),
        )
    with right:
        side_b_civ, side_b_counts = composition_controls(
            "side_b",
            "Side B",
            data,
            "vietnamese",
            ("arbalester", "halberdier"),
        )

    side_a_groups = resolve_composition(side_a_civ, side_a_counts, composition_data=data)
    side_b_groups = resolve_composition(side_b_civ, side_b_counts, composition_data=data)

    stats_a, stats_b = st.columns(2, gap="large")
    with stats_a:
        render_unit_stats("Side A Stats", side_a_groups)
    with stats_b:
        render_unit_stats("Side B Stats", side_b_groups)

    cost_a, cost_b = st.columns(2, gap="large")
    with cost_a:
        render_resource_pie("Side A Starting Resources", side_a_groups)
    with cost_b:
        render_resource_pie("Side B Starting Resources", side_b_groups)

    target_a, target_b = st.columns(2, gap="large")
    with target_a:
        side_a_targets = targeting_controls(
            "side_a",
            "Side A Targeting",
            side_a_groups,
            side_b_groups,
            parameters,
        )
    with target_b:
        side_b_targets = targeting_controls(
            "side_b",
            "Side B Targeting",
            side_b_groups,
            side_a_groups,
            parameters,
        )

    signature = result_signature(
        side_a_civ,
        side_a_counts,
        side_b_civ,
        side_b_counts,
        side_a_targets,
        side_b_targets,
        parameters,
        int(max_periods),
    )
    run = st.button("Run deterministic simulation", type="primary", use_container_width=True)
    if run:
        st.session_state["manual_matchup_signature"] = signature
        st.session_state["manual_matchup_result"] = simulate_composition_battle(
            side_a_civ,
            side_a_counts,
            side_b_civ,
            side_b_counts,
            parameters,
            composition_data=data,
            target_overrides={
                "side_a": side_a_targets,
                "side_b": side_b_targets,
            },
            max_periods=int(max_periods),
        )

    if st.session_state.get("manual_matchup_signature") == signature:
        render_result_summary(
            st.session_state["manual_matchup_result"],
            side_a_groups,
            side_b_groups,
        )
    else:
        st.info("Choose units and targets, then run the deterministic simulation.")
