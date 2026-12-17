"""Regression tests for profile README project and framework reporting."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_code_stats


class FrameworkDetectionTests(unittest.TestCase):
    def test_detects_nextjs_as_a_framework(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "package.json").write_text(json.dumps({
                "dependencies": {"next": "15.0.0", "react": "19.0.0"},
            }), encoding="utf-8")
            self.assertEqual(update_code_stats.detect_frameworks(root), ["Next.js", "React"])

    def test_does_not_infer_framework_from_typescript_file_extension(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "page.tsx").write_text("export default function Page() {}", encoding="utf-8")
            self.assertEqual(update_code_stats.detect_frameworks(root), [])
            self.assertEqual(update_code_stats.language_for_path("app/page.tsx"), "TypeScript")

    def test_contribution_streaks_count_consecutive_active_days(self):
        contribution_days = [
            {"date": "2026-01-01", "contributionCount": 2},
            {"date": "2026-01-02", "contributionCount": 1},
            {"date": "2026-01-03", "contributionCount": 0},
            {"date": "2026-01-04", "contributionCount": 1},
            {"date": "2026-01-05", "contributionCount": 1},
            {"date": "2026-01-06", "contributionCount": 1},
            {"date": "2026-01-07", "contributionCount": 0},
        ]
        result = update_code_stats.calculate_contribution_streaks(
            contribution_days,
            today=update_code_stats.dt.date(2026, 1, 7),
        )
        self.assertEqual(result["currentStreakDays"], 3)
        self.assertEqual(result["longestStreakDays"], 3)

    def test_renderer_uses_one_daily_generated_stats_svg(self):
        output = update_code_stats.build_readme_block({})
        self.assertIn("assets/profile/stats.svg", output)
        self.assertIn('alt="GitHub statistics"', output)
        self.assertNotIn("<table", output)
        self.assertNotIn("owned /", output)

    def test_stats_svg_contains_activity_and_language_metrics(self):
        stats = {
            "totals": {"repositories": 9, "lines": 1200},
            "githubActivity": {
                "available": True,
                "totalCommits": 845,
                "currentStreakDays": 4,
                "longestStreakDays": 16,
            },
            "languages": [
                {"language": "TypeScript", "lines": 900},
                {"language": "Python", "lines": 300},
            ],
        }
        output = update_code_stats.build_stats_svg(stats)
        self.assertIn("TOTAL COMMITS", output)
        self.assertIn(">845</text>", output)
        self.assertIn("STREAK / DAYS", output)
        self.assertIn("MAX STREAK / DAYS", output)
        self.assertIn("TypeScript", output)
        self.assertIn("Python", output)
        self.assertNotIn("linearGradient", output)
        self.assertNotIn("filter", output)



if __name__ == "__main__":
    unittest.main()
