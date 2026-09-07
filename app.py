"""Streamlit entry point for the AoE2 damage calculator."""

from __future__ import annotations

import html

import streamlit as st

from damage_calculations import (
    AGE_NAMES,
    CombatDataset,
    DamageResult,
    ResolvedUnit,
    Upgrade,
    calculate_damage,
    get_dataset,
    resolve_civilization_unit,
)


st.set_page_config(page_title="AoE2 Damage Lab", page_icon=":crossed_swords:", layout="wide")

st.markdown(
    """
    <style>
    .block-container {max-width: 1500px; padding-top: 2rem; padding-bottom: 3rem;}
    h1 {letter-spacing: -0.035em;}
    .subtle {color: #6b7280; font-size: .9rem;}
    .duel-card {
        border: 1px solid rgba(128,128,128,.25); border-radius: 14px;
        padding: 1rem 1.1rem; margin: .5rem 0 1rem 0; background: rgba(128,128,128,.04);
    }
    .duel-card .name {font-weight: 700; font-size: 1.12rem; margin-bottom: .2rem;}
    .duel-card .stat {font-size: 1.8rem; font-weight: 750; line-height: 1.1;}
    .duel-card .label {color: #6b7280; font-size: .8rem; text-transform: uppercase; letter-spacing: .06em;}
    .versus {text-align: center; color: #9a6b24; font-weight: 800; letter-spacing: .12em; margin: .25rem 0 .8rem;}
    .section-label {color: #6b7280; font-size: .78rem; text-transform: uppercase; letter-spacing: .08em; margin: .3rem 0;}
    .resource-row {display: flex; flex-wrap: wrap; gap: .45rem; margin-top: .75rem;}
    .resource-chip {
        border-radius: 999px; padding: .28rem .65rem; font-size: .84rem; font-weight: 700;
        border: 1px solid transparent;
    }
    .resource-food {background: rgba(86, 140, 74, .12); color: #365b2f; border-color: rgba(86, 140, 74, .22);}
    .resource-wood {background: rgba(125, 91, 56, .10); color: #6f4d2b; border-color: rgba(125, 91, 56, .22);}
    .resource-gold {background: rgba(194, 145, 34, .12); color: #8a6510; border-color: rgba(194, 145, 34, .24);}
    .resource-stone {background: rgba(92, 104, 118, .10); color: #485463; border-color: rgba(92, 104, 118, .22);}
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_resource
def dataset() -> CombatDataset:
    return get_dataset()


def format_number(value: float) -> str:
    return str(int(value)) if value.is_integer() else f"{value:g}"


def format_decimal(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def upgrade_effect_text(upgrade: Upgrade) -> str:
    """Describe every result-affecting modifier shown by an upgrade checkbox."""

    effects: list[str] = []
    if upgrade.hp:
        effects.append(f"{upgrade.hp:+g} HP")
    for armor_class, amount in upgrade.attacks.items():
        label = armor_class.replace("_", " ").title()
        if armor_class in {"melee", "pierce"}:
            effects.append(f"{amount:+g} {label.lower()} attack")
        else:
            effects.append(f"{amount:+g} vs. {label}")
    for armor_class, amount in upgrade.armors.items():
        label = armor_class.replace("_", " ")
        effects.append(f"{amount:+g} {label} armor")
    return ", ".join(effects)


def format_cost_summary(unit: ResolvedUnit) -> str:
    parts: list[str] = []
    if unit.costs.food:
        parts.append(f"{format_number(unit.costs.food)} food")
    if unit.costs.wood:
        parts.append(f"{format_number(unit.costs.wood)} wood")
    if unit.costs.gold:
        parts.append(f"{format_number(unit.costs.gold)} gold")
    if unit.costs.stone:
        parts.append(f"{format_number(unit.costs.stone)} stone")
    return " | ".join(parts)


def resource_chip(label: str, value: float, css_class: str) -> str:
    return f'<span class="resource-chip {css_class}">{label} {format_decimal(value)}</span>'


def unit_controls(side: str, title: str, data: CombatDataset, default_index: int) -> ResolvedUnit:
    with st.container(border=True):
        st.subheader(title)
        civilization_id = st.selectbox(
            "Civilization",
            data.civilization_ids,
            format_func=data.civilization_name,
            key=f"{side}_civilization",
        )
        selected_age = st.selectbox(
            "Age",
            AGE_NAMES,
            index=len(AGE_NAMES) - 1,
            key=f"{side}_age",
        )
        line_ids = list(data.line_ids_for(civilization_id, selected_age))
        line_id = st.selectbox(
            "Unit line",
            line_ids,
            index=min(default_index, len(line_ids) - 1),
            format_func=lambda item: f"{data.lines[item].building} | {data.lines[item].name}",
            key=f"{side}_line",
        )
        line = data.lines[line_id]
        tier_ids = list(data.tier_ids_for(civilization_id, line_id, selected_age))
        tier_by_id = {tier.id: tier for tier in line.tiers}
        tier_id = st.radio(
            "Unit tier",
            tier_ids,
            index=len(tier_ids) - 1,
            format_func=lambda item: tier_by_id[item].name,
            key=f"{side}_{civilization_id}_{selected_age}_{line_id}_tier",
        )
        selected_tier = tier_by_id[tier_id]
        st.caption(f"{selected_tier.age} | {line.building}")

        upgrades = data.upgrades_for(line_id, civilization_id, selected_age)
        selected_upgrades: list[str] = []
        st.markdown("##### Research")
        if upgrades:
            for upgrade in upgrades:
                if st.checkbox(
                    upgrade.name,
                    key=f"{side}_{civilization_id}_{selected_age}_{line_id}_{upgrade.id}",
                    help=upgrade_effect_text(upgrade),
                ):
                    selected_upgrades.append(upgrade.id)
        else:
            st.caption("No result-affecting research for this civ and unit in this dataset.")

    return resolve_civilization_unit(
        civilization_id,
        line_id,
        tier_id,
        selected_upgrades,
        age=selected_age,
        dataset=data,
    )


def effective_card(unit: ResolvedUnit) -> None:
    attack_type = unit.main_attack_type.title()
    upgrades = ", ".join(unit.upgrade_names) if unit.upgrade_names else "No research"
    bonuses = ", ".join(unit.bonus_descriptions) if unit.bonus_descriptions else "No passive combat bonus"
    st.markdown(
        f"""
        <div class="duel-card">
          <div class="name">{html.escape(unit.name)}</div>
          <div class="subtle">{html.escape(unit.civilization_name)} | {html.escape(unit.age)} | {html.escape(upgrades)}</div>
          <div class="subtle">Bonuses: {html.escape(bonuses)}</div>
          <br>
          <span class="stat">{format_number(unit.main_attack)}</span>
          <span class="label"> {attack_type} attack</span><br>
          <span class="subtle">{format_number(unit.hp)} HP | {format_number(unit.melee_armor)}/{format_number(unit.pierce_armor)} armor</span>
          <br><span class="subtle">{format_cost_summary(unit)} | {format_number(unit.costs.total)} total resources</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def damage_card(result: DamageResult) -> None:
    st.markdown(
        f"""
        <div class="duel-card">
          <div class="name">{html.escape(result.attacker.name)} -&gt; {html.escape(result.defender.name)}</div>
          <span class="stat">{format_number(result.damage)}</span>
          <span class="label"> damage / hit</span><br>
          <span class="subtle">{result.hits_to_kill} hits to defeat {html.escape(result.defender.name)}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def economic_card(result: DamageResult) -> None:
    chips = "".join(
        [
            resource_chip("Food", result.resource_loss.food, "resource-food"),
            resource_chip("Wood", result.resource_loss.wood, "resource-wood"),
            resource_chip("Gold", result.resource_loss.gold, "resource-gold"),
            resource_chip("Stone", result.resource_loss.stone, "resource-stone"),
        ]
    )
    st.markdown(
        f"""
        <div class="duel-card">
          <div class="name">{html.escape(result.attacker.name)} -&gt; {html.escape(result.defender.name)}</div>
          <div class="section-label">Economic impact per hit</div>
          <span class="stat">{format_decimal(result.resource_loss_total)}</span>
          <span class="label"> resources removed</span><br>
          <span class="subtle">{format_decimal(result.hp_fraction_removed * 100)}% of {html.escape(result.defender.name)} HP | target cost {format_number(result.defender.costs.total)}</span>
          <div class="resource-row">{chips}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def breakdown(result: DamageResult) -> None:
    if not result.contributions:
        st.write("Minimum-damage rule: **1**")
        return
    for armor_class, amount in result.contributions.items():
        label = armor_class.replace("_", " ").title()
        st.write(f"{label}: **{format_number(amount)}**")


data = dataset()
st.title("AoE2 Damage Lab")
st.markdown(
    '<p class="subtle">Civilization-aware Definitive Edition combat | current local dataset</p>',
    unsafe_allow_html=True,
)

left_column, center_column, right_column = st.columns([1.05, 1.25, 1.05], gap="large")
with left_column:
    left_unit = unit_controls("left", "Unit A", data, default_index=0)
with right_column:
    right_unit = unit_controls("right", "Unit B", data, default_index=7)

left_to_right = calculate_damage(left_unit, right_unit)
right_to_left = calculate_damage(right_unit, left_unit)

with center_column:
    st.markdown('<div class="versus">MATCHUP</div>', unsafe_allow_html=True)
    stat_left, stat_right = st.columns(2)
    with stat_left:
        effective_card(left_unit)
    with stat_right:
        effective_card(right_unit)
    damage_card(left_to_right)
    damage_card(right_to_left)
    econ_left, econ_right = st.columns(2)
    with econ_left:
        economic_card(left_to_right)
    with econ_right:
        economic_card(right_to_left)
    with st.expander("Damage-class breakdown"):
        col_a, col_b = st.columns(2)
        with col_a:
            st.markdown(f"**{left_unit.name} -> {right_unit.name}**")
            breakdown(left_to_right)
        with col_b:
            st.markdown(f"**{right_unit.name} -> {left_unit.name}**")
            breakdown(right_to_left)
    st.caption(
        "Successful primary hits at equal elevation. Accuracy, extra projectiles, splash, "
        "reload speed, range, and research costs are excluded. Passive damage-relevant "
        "civilization bonuses in the dataset are applied."
    )
