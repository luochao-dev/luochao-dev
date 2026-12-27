from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

from activity import Event, PROJECTS, tickets, verify_repo
from generate import daily_counts, generate, landed_pulls, safe_title, timeline

DAY = date(2026, 1, 1)
REPO = next(iter(PROJECTS))


class ProfileTests(unittest.TestCase):
    def test_public_projects_only(self):
        for name, visibility in [(REPO, "PRIVATE"), ("other/code", "PUBLIC"), (REPO, "INTERNAL")]:
            with self.assertRaises(ValueError):
                verify_repo({"nameWithOwner": name, "visibility": visibility}, REPO)
        with self.assertRaises(ValueError):
            generate([Event("other/code", "issues", "1", "Other", DAY)], DAY)

    def test_unmerged_pull_requires_matching_commit(self):
        pr = Event(REPO, "pull", "12", "First", DAY)
        commit = Event(REPO, "commit", "a" * 40, "First", DAY, DAY, "12")
        other = Event("other/repo", "commit", "b" * 40, "Second", DAY, DAY, "12")
        self.assertEqual(landed_pulls([pr, other]), [])
        self.assertEqual(landed_pulls([pr, commit])[0].related, commit.ref)

    def test_native_merge_counts_once(self):
        pr = Event(REPO, "pull", "1", "First", DAY, DAY)
        commit = Event(REPO, "commit", "a" * 40, "First", DAY, DAY, "1")
        self.assertEqual(landed_pulls([pr]), [pr])
        self.assertEqual(len(landed_pulls([pr, commit])), 1)

    def test_rolling_window_and_year_archive(self):
        events = [Event(REPO, "issues", str(i), "Title", DAY - timedelta(days=i))
                  for i in (0, 364, 365)]
        with TemporaryDirectory() as directory:
            root = Path(directory)
            generate(events, DAY, root)
            svg = ElementTree.parse(root / "assets/activity.svg")
            self.assertEqual(len(svg.findall(".//{*}rect/{*}title")), 365)
            self.assertIn("2 issues", svg.find("{*}desc").text)
            self.assertNotIn("2 contributions", (root / "assets/activity.svg").read_text())
            self.assertNotIn("2 contributions", (root / "README.md").read_text())
            self.assertTrue((root / "assets/2025.svg").is_file())

    def test_incomplete_response_is_rejected(self):
        with patch("activity.pages", return_value=[{"search": {"issueCount": 5, "nodes": []}}]):
            with self.assertRaises(RuntimeError):
                tickets(REPO, "pull")

    def test_anonymous_days_change_only_calendar_cells(self):
        event = Event(REPO, "issues", "1", "Public topic", DAY)
        extra = daily_counts('{"2026-01-01":2,"2025-12-31":4,"2023-03-07":3}')
        with TemporaryDirectory() as directory:
            root = Path(directory)
            generate([event], DAY, root)
            original = (root / "README.md").read_text()
            generate([event], DAY, root, extra_days=extra)
            self.assertEqual(original.split("<details>")[0], (root / "README.md").read_text().split("<details>")[0])
            chart = (root / "assets/activity.svg").read_text()
            self.assertIn("2026-01-01 · 3 contributions", chart)
            self.assertIn("2025-12-31 · 4 contributions", chart)
            self.assertIn("1 issue", chart)
            self.assertNotIn("2023-03-07", chart)
            self.assertIn("2023-03-07 · 3 contributions", (root / "assets/2023.svg").read_text())

    def test_anonymous_input_is_strict(self):
        for payload in ('{}', '[]', '{"repo":"other/code"}', '{"2026-01-01":true}',
                        '{"2026-01-01":-2}', '{"2026-01-01":2,"title":"text"}'):
            with self.assertRaises(ValueError):
                daily_counts(payload)

    def test_timeline_preserves_links_and_groups_merged_commit(self):
        pr = Event(REPO, "pull", "12", "First", DAY)
        sha = "a" * 40
        commit = Event(REPO, "commit", sha, "First", DAY, DAY, "12")
        text = "\n".join(timeline([pr, commit]))
        self.assertEqual(text.count("First"), 1)
        self.assertIn(pr.url, text)
        self.assertIn(commit.url, text)
        self.assertIn("Merged", text)
        self.assertNotIn("<details>", text)

    def test_timeline_folds_after_three_active_months(self):
        events = [Event(REPO, "issues", str(i), "Topic", day) for i, day in enumerate(
            [date(2025, 6, 1), DAY, date(2025, 10, 2), date(2025, 6, 3), date(2025, 11, 2)]
        )]
        text = "\n".join(timeline(events))
        recent, older = text.split("<summary>Show more activity</summary>")
        self.assertLess(recent.index("January 2026"), recent.index("November 2025"))
        self.assertIn("October 2025", recent)
        self.assertEqual(older.count("June 2025"), 1)
        self.assertEqual(older.count("Topic"), 2)
        self.assertEqual(timeline([]), [])

    def test_titles_cannot_embed_images_or_markup(self):
        title = safe_title("[x](https://example.com) | <img>\nheading")
        self.assertNotIn("<img>", title)
        self.assertNotIn("https://", title)
        self.assertNotIn("\n", title)
        self.assertIn("&lt;img&gt;", title)
