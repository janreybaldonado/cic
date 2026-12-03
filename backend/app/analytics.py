from collections import defaultdict
from collections.abc import Iterable
from math import sqrt


def normalize_skill_tags(value: str | None) -> list[str]:
    if not value:
        return []
    return list(dict.fromkeys(
        tag.strip().casefold()
        for tag in value.replace(";", ",").replace("|", ",").split(",")
        if tag.strip()
    ))


def calculate_skill_zscores(programs: Iterable, labor_signals: Iterable) -> dict:
    demand_by_skill: dict[str, int] = defaultdict(int)
    for signal in labor_signals:
        for skill in normalize_skill_tags(signal.skill_tags):
            demand_by_skill[skill] += signal.vacancies

    demands = list(demand_by_skill.values())
    mean = sum(demands) / len(demands) if demands else 0
    standard_deviation = sqrt(sum((value - mean) ** 2 for value in demands) / len(demands)) if demands else 0
    scores = {
        skill: (demand - mean) / standard_deviation if standard_deviation else 0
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
        "formula": "z = (skill vacancies - mean skill vacancies) / population standard deviation",
        "comparisonGroup": "All explicitly tagged labor-signal skills across NIR",
        "populationSize": len(demands),
        "mean": round(mean, 2),
        "standardDeviation": round(standard_deviation, 2),
        "method": "Population standard deviation",
        "skills": [
            {"skill": skill, "vacancies": demand, "zScore": round(scores[skill], 2)}
            for skill, demand in sorted(demand_by_skill.items())
        ],
        "programScores": program_scores,
    }


def recommend_capacity(base_capacity: int, demand_z: float, placement_rate: float) -> int:
    demand_adjustment = max(-0.15, min(0.25, demand_z * 0.08))
    placement_factor = min(1, max(0.5, placement_rate))
    return max(0, round(base_capacity * (1 + demand_adjustment) * (0.85 + placement_factor * 0.15)))
