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

    def test_renderer_outputs_only_compact_total_metrics(self):
        stats = {
            "generatedAt": "2026-11-29T00:20:00Z",
            "totals": {
                "repositories": 21, "ownedRepositories": 19, "contributorRepositories": 2,
                "files": 3737, "lines": 826694, "characters": 35942253, "words": 3735994,
                "stars": 3, "forks": 4, "failedRepositories": 0,
            },
            "repositories": [],
        }
        output = update_code_stats.build_readme_block(stats)
        self.assertIn("MY TOTAL STATS", output)
        self.assertIn("REPOSITORIES", output)
        self.assertIn("FILES", output)
        self.assertIn("826,694", output)
        self.assertIn("35,942,253", output)
        self.assertIn("3,735,994", output)
        self.assertNotIn("2026-11-29", output)
        self.assertNotIn("owned /", output)
        self.assertNotIn("repository-by-repository", output)
        self.assertNotIn("<details>", output)



if __name__ == "__main__":
    unittest.main()
