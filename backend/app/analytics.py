from collections import defaultdict
from collections.abc import Iterable
from math import sqrt
import re

from .geography import canonical_nir_geography

DEFAULT_ANALYTICS_SETTINGS = {
    "demand_z_score_method": "population",
    "skill_z_score_method": "population",
    "capacity_demand_weight": 0.08,
    "capacity_min_adjustment": -0.15,
    "capacity_max_adjustment": 0.25,
    "placement_rate_floor": 0.5,
    "placement_rate_ceiling": 1.0,
    "placement_weight": 0.15,
    "reduce_intake_ratio": 1.25,
    "increase_intake_ratio": 0.85,
}


def current_labor_signals(labor_signals: Iterable) -> list:
    """Return signals from each category's latest unambiguous period."""
    signals = list(labor_signals)
    periods_by_category: dict[str, set[str]] = defaultdict(set)
    for signal in signals:
        if canonical_nir_geography(getattr(signal, "province", "") or "") is None:
            continue
        period = signal.reporting_period.strip()
        if period.casefold() not in {"", "unspecified", "demo data"}:
            periods_by_category[signal.category.strip().casefold()].add(period)

    latest_period_by_category = {}
    for category, periods in periods_by_category.items():
        if len(periods) == 1:
            latest_period_by_category[category] = next(iter(periods))
        elif periods and all(re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", period) for period in periods):
            latest_period_by_category[category] = max(periods)
        elif periods and all(re.fullmatch(r"\d{4}-Q[1-4]", period, re.IGNORECASE) for period in periods):
            latest_period_by_category[category] = max(periods, key=str.upper)
        else:
            latest_period_by_category[category] = None
    return [
        signal for signal in signals
        if latest_period_by_category.get(signal.category.strip().casefold())
        and signal.reporting_period.strip().casefold() == latest_period_by_category[signal.category.strip().casefold()].casefold()
        and canonical_nir_geography(getattr(signal, "province", "") or "") is not None
    ]


def aggregate_program_demand(programs: Iterable, labor_signals: Iterable) -> dict[str, dict]:
    """Aggregate vacancy counts by program category using current snapshots.

    Ambiguous or placeholder periods fall back to manually entered demand.
    """
    programs = list(programs)
    selected_signals = current_labor_signals(labor_signals)
    totals_by_category: dict[str, int] = defaultdict(int)
    period_by_category: dict[str, str] = {}
    for signal in selected_signals:
        category_key = signal.category.strip().casefold()
        totals_by_category[category_key] += signal.vacancies
        period_by_category[category_key] = signal.reporting_period.strip()

    return {
        program.id: {
            "demand": totals_by_category.get(program.category.strip().casefold(), program.demand),
            "demandSource": "labor signals" if program.category.strip().casefold() in totals_by_category else "manual program input",
            "reportingPeriod": period_by_category.get(program.category.strip().casefold()),
        }
        for program in programs
    }


def normalize_skill_tags(value: str | None) -> list[str]:
    if not value:
        return []
    return list(dict.fromkeys(
        tag.strip().casefold()
        for tag in value.replace(";", ",").replace("|", ",").split(",")
        if tag.strip()
    ))


def calculate_standard_deviation(values: Iterable[float], method: str = "population") -> float:
    """Calculate population or sample standard deviation with a safe small-N result."""
    values = list(values)
    if not values or (method == "sample" and len(values) < 2):
        return 0.0
    mean = sum(values) / len(values)
    divisor = len(values) if method == "population" else len(values) - 1
    return sqrt(sum((value - mean) ** 2 for value in values) / divisor)


def calculate_z_score(value: float, mean: float, standard_deviation: float) -> float:
    """A zero-variance comparison group has no relative spread, so return zero."""
    return (value - mean) / standard_deviation if standard_deviation else 0.0


def calculate_skill_zscores(programs: Iterable, labor_signals: Iterable, standard_deviation_method: str = "population") -> dict:
    demand_by_skill: dict[str, int] = defaultdict(int)
    for signal in labor_signals:
        for skill in normalize_skill_tags(signal.skill_tags):
            demand_by_skill[skill] += signal.vacancies

    demands = list(demand_by_skill.values())
    mean = sum(demands) / len(demands) if demands else 0
    standard_deviation = calculate_standard_deviation(demands, standard_deviation_method)
    scores = {
        skill: calculate_z_score(demand, mean, standard_deviation)
        for skill, demand in demand_by_skill.items()
    }

    program_scores = {}
    for program in programs:
        skills = normalize_skill_tags(program.skill_tags)
        matched = [skill for skill in skills if skill in scores]
        program_scores[program.id] = {
            "skills": skills,
            "matchedSkills": matched,
            "skillDemandZ": round(sum(scores[skill] for skill in matched) / len(matched), 2) if matched else None,
        }

    return {
        "formula": f"z = (skill vacancies - mean skill vacancies) / {standard_deviation_method} standard deviation",
        "comparisonGroup": "All explicitly tagged labor-signal skills across NIR",
        "populationSize": len(demands),
        "mean": round(mean, 2),
        "standardDeviation": round(standard_deviation, 2),
        "method": f"{standard_deviation_method.title()} standard deviation",
        "skills": [
            {"skill": skill, "vacancies": demand, "zScore": round(scores[skill], 2)}
            for skill, demand in sorted(demand_by_skill.items())
        ],
        "programScores": program_scores,
    }


def recommend_capacity(base_capacity: int, demand_z: float, placement_rate: float, settings: dict | None = None) -> int:
    settings = settings or {}
    demand_weight = settings.get("capacity_demand_weight", 0.08)
    min_adjustment = settings.get("capacity_min_adjustment", -0.15)
    max_adjustment = settings.get("capacity_max_adjustment", 0.25)
    placement_min = settings.get("placement_rate_floor", 0.5)
    placement_max = settings.get("placement_rate_ceiling", 1.0)
    placement_weight = settings.get("placement_weight", 0.15)
    demand_adjustment = max(min_adjustment, min(max_adjustment, demand_z * demand_weight))
    placement_factor = min(placement_max, max(placement_min, placement_rate))
    return max(0, round(base_capacity * (1 + demand_adjustment) * (1 - placement_weight + placement_factor * placement_weight)))
