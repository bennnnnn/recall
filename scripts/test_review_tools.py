"""Run with python3 -m unittest discover -s scripts -p test_review_tools.py."""

import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import check_codex_review as codex
import openrouter_review as review


class ReviewTests(unittest.TestCase):
    def test_requires_bot_completion_on_current_head_with_no_open_findings(self):
        def status(sha="abc", state="completed", findings=False, login=codex.BOT):
            info = {
                "commit_sha": sha,
                "status": state,
                "has_unresolved_findings": findings,
            }
            data = json.dumps({"code_review": info})
            return codex.review_status(
                [
                    {
                        "user": {"login": login},
                        "body": f"<!-- codex-review-state:v1 {data} -->",
                    }
                ],
                "abc",
            )

        self.assertEqual(status(), "reviewed")
        self.assertEqual(status(login="someone"), "missing")
        self.assertEqual(status(sha="old"), "stale")
        self.assertEqual(status(state="running"), "running")
        self.assertEqual(status(findings=True), "findings")
        self.assertEqual(status(findings=None), "incomplete")

    @patch.object(codex, "gh")
    def test_one_scoped_request_per_head(self, gh):
        pr = {
            "state": "open",
            "draft": False,
            "head": {"sha": "abc"},
            "additions": 450,
            "deletions": 1,
        }
        files = [[{"filename": "apps/mobile/features/chat/useChat.ts"}]]
        gh.side_effect = [pr, [[]], files, pr, {}]
        self.assertEqual(codex.check("owner/repo", 1, True), "requested")
        text = gh.call_args.args[-1].removeprefix("body=")
        self.assertIn("@codex review", text)
        self.assertIn("subsystem", text)
        self.assertIn("pagination", text)
        gh.side_effect = [pr, [[{"user": {"login": "owner"}, "body": text}]], files]
        self.assertEqual(codex.check("owner/repo", 1, True), "missing")

    @patch.object(review.time, "sleep")
    @patch.object(review.urllib.request, "urlopen")
    def test_nemotron_provider_errors_retry_only_on_free_routes(self, urlopen, sleep):
        for code in (400, 404):
            urlopen.side_effect = [
                HTTPError("url", code, "provider", {}, None),
                io.BytesIO(b'{"ok":true}'),
            ]
            response = review._complete(
                {"model": review.NEMOTRON, "response_format": {}, "reasoning": {}},
                "test",
                free_review=True,
            )
            self.assertTrue(response["ok"])
            retry = json.loads(urlopen.call_args.args[0].data)
            self.assertTrue(
                all(
                    model.startswith("nvidia/") and model.endswith(":free")
                    for model in retry["models"]
                )
            )
            self.assertNotIn("reasoning", retry)
            self.assertNotIn("response_format", retry)

    @patch.object(review.urllib.request, "urlopen")
    def test_no_retry_for_paid_requests_or_invalid_credentials(self, urlopen):
        for code, free in [(400, False), (401, True), (403, True)]:
            urlopen.reset_mock()
            urlopen.side_effect = HTTPError("url", code, "error", {}, None)
            with self.assertRaises(SystemExit):
                review._complete({}, "test", free_review=free)
            urlopen.assert_called_once()

    @patch.object(review, "ask", return_value={"findings": [], "unparsed": "bad"})
    @patch.object(review, "pr_material", return_value="diff")
    def test_incomplete_review_cannot_pass_as_clean(self, material, ask):
        with (
            patch(
                "sys.argv",
                [
                    "review",
                    "pr",
                    "--model",
                    "m",
                    "--base",
                    "a",
                    "--head",
                    "b",
                    "--out",
                    "unused",
                ],
            ),
            self.assertRaisesRegex(SystemExit, "incomplete"),
        ):
            review.main()
