import unittest
from types import SimpleNamespace

from app.analytics import calculate_skill_zscores, calculate_standard_deviation, calculate_z_score, current_labor_signals, normalize_skill_tags, recommend_capacity


class AnalyticsTests(unittest.TestCase):
    def test_skill_scores_use_population_demand_and_match_program_tags(self):
        programs = [
            SimpleNamespace(id="it", skill_tags="Python; SQL"),
            SimpleNamespace(id="arts", skill_tags="Design"),
            SimpleNamespace(id="unmapped", skill_tags="No current vacancies"),
        ]
        signals = [
            SimpleNamespace(skill_tags="python, sql", vacancies=10),
            SimpleNamespace(skill_tags="design", vacancies=30),
        ]

        result = calculate_skill_zscores(programs, signals)

        self.assertEqual(result["populationSize"], 3)
        self.assertEqual(result["programScores"]["it"]["matchedSkills"], ["python", "sql"])
        self.assertIsNotNone(result["programScores"]["it"]["skillDemandZ"])
        self.assertIsNone(result["programScores"]["unmapped"]["skillDemandZ"])
        self.assertAlmostEqual(result["mean"], 16.67, places=2)

    def test_skill_normalization_deduplicates_case_and_separators(self):
        self.assertEqual(normalize_skill_tags("Python; SQL, python|"), ["python", "sql"])

    def test_capacity_recommendation_keeps_existing_policy_bounds(self):
        self.assertEqual(recommend_capacity(0, 0, 1), 0)
        self.assertGreaterEqual(recommend_capacity(100, -4, 0), 0)
        self.assertLessEqual(recommend_capacity(100, 4, 1), 125)

    def test_z_score_supports_population_and_sample_standard_deviation(self):
        values = [2, 4, 6]
        self.assertAlmostEqual(calculate_standard_deviation(values, "population"), (8 / 3) ** 0.5)
        self.assertEqual(calculate_standard_deviation(values, "sample"), 2)
        self.assertEqual(calculate_standard_deviation([5], "sample"), 0)
        self.assertEqual(calculate_z_score(5, 5, 0), 0)

    def test_skill_z_score_method_is_configurable(self):
        programs = [SimpleNamespace(id="it", skill_tags="python")]
        signals = [
            SimpleNamespace(skill_tags="python", vacancies=10),
            SimpleNamespace(skill_tags="sql", vacancies=30),
        ]
        result = calculate_skill_zscores(programs, signals, "sample")
        self.assertEqual(result["method"], "Sample standard deviation")
        self.assertIn("sample standard deviation", result["formula"])
        self.assertEqual(result["programScores"]["it"]["skillDemandZ"], -0.71)

    def test_capacity_parameters_are_adjustable(self):
        policy = {
            "capacity_demand_weight": 0.1,
            "capacity_min_adjustment": -0.2,
            "capacity_max_adjustment": 0.3,
            "placement_rate_floor": 0.4,
            "placement_weight": 0.2,
        }
        self.assertEqual(recommend_capacity(100, 2, 0.1, policy), 106)

    def test_current_analytics_excludes_national_or_out_of_region_vacancy_rows(self):
        signals = [
            SimpleNamespace(category="IT", reporting_period="2026-Q1", province="Negros Occidental"),
            SimpleNamespace(category="IT", reporting_period="2026-Q1", province="Philippines"),
            SimpleNamespace(category="IT", reporting_period="2026-Q1", province="Region VI"),
        ]
        self.assertEqual(current_labor_signals(signals), [signals[0]])


if __name__ == "__main__":
    unittest.main()
