import unittest
from types import SimpleNamespace

from app.analytics import calculate_skill_zscores, normalize_skill_tags, recommend_capacity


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


if __name__ == "__main__":
    unittest.main()
