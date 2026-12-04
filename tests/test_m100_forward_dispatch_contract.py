"""Regression guard for real scheduled capture -> freeze chain.

GitHub suppresses push event workflows for commits made with GITHUB_TOKEN.
The capture job must use an explicit workflow_dispatch after a successful
commit to main, never on a failed or unchanged capture.
"""
from pathlib import Path
import unittest

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"


class ScheduledCaptureFreezeContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.capture = (WORKFLOWS / "m100-forward-fixtures.yml").read_text()
        cls.freeze = (WORKFLOWS / "m100-forward-xg-freeze.yml").read_text()
        cls.postmatch = (WORKFLOWS / "m100-forward-postmatch.yml").read_text()
        cls.xg_import = (WORKFLOWS / "import-understat-xg.yml").read_text()
        cls.source_archive = (WORKFLOWS / "archive-understat-historical-bodies.yml").read_text()
        cls.report_rebuild = (WORKFLOWS / "rebuild-all-reports.yml").read_text()

    def test_downstream_workflow_supports_manual_dispatch(self):
        self.assertIn("  workflow_dispatch:", self.freeze)
        self.assertIn("      - 'data/matches/m100_forward_fixture_index.json'", self.freeze)
        self.assertIn("  workflow_dispatch:", self.postmatch)
        self.assertIn("group: m100-postmatch-review", self.postmatch)
        self.assertIn("if: github.ref == 'refs/heads/main' && (github.event_name == 'schedule' || github.event_name == 'workflow_dispatch')", self.capture)
        self.assertIn("group: m100-forward-freeze", self.freeze)
        self.assertIn("id: cohort", self.freeze)
        self.assertIn("steps.cohort.outputs.new_cohort == 'true'", self.freeze)
        self.assertIn("gh workflow run rebuild-all-reports.yml", self.freeze)

    def test_dispatch_has_actions_write_and_token(self):
        self.assertIn("permissions:\n  contents: write\n  actions: write\n", self.capture)
        step = self.capture.split("      - name: Trigger freeze of newly published real fixtures\n", 1)[1]
        self.assertIn("GH_TOKEN: ${{ github.token }}", step)
        self.assertIn(
            'gh workflow run m100-forward-xg-freeze.yml --ref main --repo "$GITHUB_REPOSITORY"',
            step,
        )

    def test_dispatch_only_after_successful_main_publish(self):
        self.assertIn("      - name: Publish latest source observation index to main\n        id: publish", self.capture)
        published = self.capture.split("      - name: Publish latest source observation index to main\n", 1)[1].split("      # GitHub Actions commits", 1)[0]
        self.assertIn('git push origin main\n            echo \'published=true\' >> "$GITHUB_OUTPUT"', published)
        dispatch = self.capture.split("      - name: Trigger freeze of newly published real fixtures\n", 1)[1]
        condition = "steps.acquire.outcome == 'success' && steps.publish.outputs.published == 'true' && github.ref == 'refs/heads/main'"
        self.assertIn("        if: " + condition + "\n", dispatch)
        self.assertNotIn("continue-on-error: true", dispatch.split("      - name:", 1)[0])


    def test_freeze_dispatches_postmatch_after_new_index_publish(self):
        self.assertIn("permissions:\n  contents: write\n  actions: write\n", self.freeze)
        publish = self.freeze.split(
            "      - name: Commit research freeze and predeclared cohort evidence\n", 1
        )[1].split("      - name: Refresh official release audit after the first cohort is committed\n", 1)[0]
        self.assertIn("        id: publish\n", publish)
        self.assertIn("git push origin main", publish)
        self.assertIn("published=true", publish)
        self.assertIn("for attempt in 1 2 3", publish)
        self.assertIn("for attempt in 1 2 3", self.postmatch)
        dispatch = self.freeze.split(
            "      - name: Trigger postmatch outcome audit for new freeze cohort\n", 1
        )[1]
        condition = "steps.freeze.outcome == 'success' && steps.publish.outputs.published == 'true' && github.ref == 'refs/heads/main'"
        self.assertIn("        if: " + condition + "\n", dispatch)
        self.assertIn("GH_TOKEN:", dispatch)
        self.assertIn("github.token", dispatch)
        self.assertIn(
            'gh workflow run m100-forward-postmatch.yml --ref main --repo "$GITHUB_REPOSITORY"',
            dispatch,
        )


    def test_integrated_reports_rebuild_after_archive_backfill(self):
        self.assertIn(
            'workflows: ["Import historical bookmaker odds", "Import historical Understat xG data", "Archive historical Understat source response bodies"]',
            self.report_rebuild,
        )

    def test_xg_import_dispatches_freeze_after_successful_main_publish(self):
        self.assertIn("permissions:\n  contents: write\n  actions: write\n", self.xg_import)
        self.assertIn("if: github.ref == 'refs/heads/main'", self.xg_import)
        publish = self.xg_import.split(
            "      - name: Commit xG archive and coverage evidence\n", 1
        )[1].split("      - name: Trigger archive backfill or M100 refresh after new xG source publication\n", 1)[0]
        self.assertIn("        id: publish\n", publish)
        self.assertIn("published=true", publish)
        dispatch = self.xg_import.split(
            "      - name: Trigger archive backfill or M100 refresh after new xG source publication\n", 1
        )[1]
        self.assertIn("steps.publish.outputs.published == 'true'", dispatch)
        self.assertIn("github.ref == 'refs/heads/main'", dispatch)
        self.assertIn("GH_TOKEN:", dispatch)
        self.assertIn("github.token", dispatch)
        self.assertIn("raw_response_bytes_archived", dispatch)
        self.assertIn("gh workflow run m100-forward-xg-freeze.yml", dispatch)
        self.assertIn("gh workflow run archive-understat-historical-bodies.yml", dispatch)

    def test_historical_source_archive_dispatches_freeze_after_publish(self):
        self.assertIn("if: github.ref == 'refs/heads/main' && github.event_name != 'pull_request'", self.source_archive)
        self.assertIn("needs.regression.outputs.importer_related_changed != 'true'", self.source_archive)
        self.assertIn("needs.regression.outputs.archive_logic_changed == 'true'", self.source_archive)
        self.assertIn("permissions:\n  contents: write\n  actions: write\n", self.source_archive)
        publish = self.source_archive.split(
            "      - name: Commit durable source-body archive\n", 1
        )[1].split("      - name: Refresh M100 research after successful archive audit\n", 1)[0]
        self.assertIn("        id: publish\n", publish)
        self.assertIn("published=true", publish)
        dispatch = self.source_archive.split(
            "      - name: Refresh M100 research after successful archive audit\n", 1
        )[1]
        self.assertIn("steps.publish.outcome == 'success'", dispatch)
        self.assertIn("steps.verify.outcome == 'success'", dispatch)
        self.assertIn("github.ref == 'refs/heads/main'", dispatch)
        self.assertIn("GH_TOKEN:", dispatch)
        self.assertIn("github.token", dispatch)
        self.assertIn("gh workflow run m100-forward-xg-freeze.yml", dispatch)



if __name__ == "__main__":
    unittest.main()
