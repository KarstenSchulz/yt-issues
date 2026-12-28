"""Offline regression tests for project issue listings and backups."""

import json
from unittest import TestCase
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from ytissues.ytlib import Project


def issue(number):
    return {
        "id": f"2-{number}",
        "idReadable": f"TEST-{number}",
        "created": None,
        "updated": None,
        "resolved": None,
        "summary": f"Issue {number}",
        "description": f"Description {number}",
        "commentsCount": number,
    }


def response(items, status=200):
    result = Mock()
    result.getcode.return_value = status
    result.read.return_value = json.dumps(items).encode()
    return result


class TestIssuePagination(TestCase):
    def setUp(self):
        env = {"YT_URL": "https://example.invalid/yt/", "YT_AUTH": "test"}
        self.enterContext(patch("ytissues.ytlib.os", environ=env))
        self.urlopen = self.enterContext(patch("urllib.request.urlopen"))
        self.project = Project("0-1")

    def check_pages(self, total, limit, expected_offsets):
        items = [issue(n) for n in range(1, total + 1)]
        offsets = []

        def fetch(req):
            self.assertLess(len(offsets), len(expected_offsets), "extra page request")
            url = urlsplit(req.full_url)
            self.assertEqual(url.path, "/yt/api/admin/projects/0-1/issues")
            query = parse_qs(url.query)
            self.assertEqual(
                query["fields"],
                [
                    "id,idReadable,created,updated,resolved,summary,"
                    "description,commentsCount"
                ],
            )
            self.assertEqual(query["$top"], ["1000"])
            skip = int(query.get("$skip", [0])[0])
            offsets.append(skip)
            size = min(limit, int(query["$top"][0]))
            return response(items[skip : skip + size])

        self.urlopen.side_effect = fetch
        issues = self.project.issues
        self.assertEqual(len(issues), total)
        self.assertEqual([i.issue_id for i in issues], [item["id"] for item in items])
        self.assertEqual(offsets, expected_offsets)
        return issues

    def test_more_than_a_thousand_issues(self):
        issues = self.check_pages(1001, 1000, [0, 1000, 1001])
        self.assertEqual(issues[-1].id_readable, "TEST-1001")
        self.assertEqual(issues[-1].description, "Description 1001")
        self.assertEqual(issues[-1].comments_count, 1001)

    def test_server_can_limit_page_size_below_top(self):
        self.check_pages(5, 2, [0, 2, 4, 5])

    def test_exactly_one_full_page(self):
        self.check_pages(1000, 1000, [0, 1000])

    def test_empty_project(self):
        self.check_pages(0, 1000, [0])

    def test_later_error_does_not_cache_a_partial_list(self):
        self.urlopen.side_effect = [response([issue(1)]), response([], 503)]
        with self.assertRaisesRegex(OSError, "503"):
            _ = self.project.issues
        self.urlopen.side_effect = [response([issue(1), issue(2)]), response([])]
        self.assertEqual([i.issue_id for i in self.project.issues], ["2-1", "2-2"])

    def test_repeated_page_raises_instead_of_looping_or_truncating(self):
        # A finite side effect also fails the test if the client keeps requesting.
        self.urlopen.side_effect = [response([issue(1)]), response([issue(1)])]
        with self.assertRaises(OSError):
            _ = self.project.issues
