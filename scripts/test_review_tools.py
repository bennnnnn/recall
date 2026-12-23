"""Run with python3 -m unittest discover -s scripts -p test_review_tools.py."""

import http.client
import io
import json
import re
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError

import check_codex_review as codex
import openrouter_review as review


class ClaudeReviewTests(unittest.TestCase):
    def diagnostic(self, outcome, messages=None, *, auth=True):
        workflow = (Path(__file__).parents[1] / ".github/workflows/claude-review.yml").read_text()
        step = workflow.split("      - name: Fail when the review did not run", 1)[1]
        self.assertIn("steps.claude.outcome != 'success'", step)
        self.assertIn("steps.claude.outputs.conclusion != 'success'", step)
        self.assertIn("OUTCOME: ${{ steps.claude.outcome }}", step)
        source = textwrap.dedent(step.split("        run: |", 1)[1])
        with TemporaryDirectory() as temp:
            if messages is not None:
                (Path(temp) / "claude-execution-output.json").write_text(json.dumps(messages))
            run = subprocess.run(
                [sys.executable, "-I", "-c", source],
                env={"RUNNER_TEMP": temp, "OUTCOME": outcome, "HAS_CLAUDE_AUTH": str(auth).lower()},
                capture_output=True,
                text=True,
            )
        self.assertEqual(run.returncode, 1)
        self.assertEqual(run.stderr, "")
        self.assertTrue(run.stdout.startswith("::error::"))
        return run.stdout

    def test_execution_failure_is_not_a_workflow_mismatch(self):
        failed = {"type": "result", "is_error": True, "result": "private details", "modelUsage": {}}
        for trace in (None, [failed], [{"type": "user", "text": "rate limit"}, failed]):
            message = self.diagnostic("failure", trace)
            self.assertIn("execution failed", message)
            self.assertNotIn("private", message)
            self.assertNotIn("skipped", message)
            self.assertNotIn("usage limit", message)

    def test_known_provider_errors_are_classified_without_printing_the_transcript(self):
        for code, expected in [
            ("rate_limit", "usage limit"),
            ("authentication_failed", "authentication"),
            ("billing_error", "billing"),
        ]:
            trace = [{"type": "assistant", "error": code, "message": "do not print this"}]
            message = self.diagnostic("failure", trace)
            self.assertIn(expected, message)
            self.assertNotIn("do not print", message)

    def test_missing_credential_and_success_without_confirmation_both_fail(self):
        self.assertIn("no credential", self.diagnostic("skipped", auth=False))
        self.assertIn("did not confirm", self.diagnostic("success"))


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
        self.assertEqual(status(state="failed"), "failed")

    # A Codex run on the head that failed left --request unable to ask again: the author had to
    # comment by hand (review of #3192). A request from before the failure no longer stands.
    @patch.object(codex, "requester", return_value="owner")
    @patch.object(codex, "gh")
    def test_a_failed_run_is_asked_for_again(self, gh, requester):
        pr = {
            "state": "open",
            "draft": False,
            "head": {"sha": "abc"},
            "additions": 10,
            "deletions": 1,
        }
        files = [[{"filename": "README.md"}]]
        text = codex.request_text("abc", files[0], 11)
        state = json.dumps(
            {
                "code_review": {
                    "commit_sha": "abc",
                    "status": "failed",
                    "has_unresolved_findings": None,
                }
            }
        )
        failed = {
            "user": {"login": codex.BOT},
            "body": f"<!-- codex-review-state:v1 {state} -->",
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-01T00:30:00Z",
        }
        # Codex wrote its state comment first and edited it in place when the run failed.
        mine = {
            "user": {"login": "owner"},
            "body": text,
            "created_at": "2026-01-01T00:10:00Z",
        }
        gh.side_effect = [pr, [[failed, mine]], files, pr, {}]
        self.assertEqual(codex.check("owner/repo", 1, True), "requested")
        self.assertEqual(gh.call_args.args[-1], "body=" + text)
        # Asked again since the failure: nothing more is posted.
        gh.reset_mock()
        again = {**mine, "created_at": "2026-01-01T00:40:00Z"}
        gh.side_effect = [pr, [[failed, mine, again]], files]
        self.assertEqual(codex.check("owner/repo", 1, True), "requested")
        self.assertEqual(gh.call_count, 3)

    @patch.object(codex, "requester", return_value="owner")
    @patch.object(codex, "gh")
    def test_one_scoped_request_per_head(self, gh, requester):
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
        self.assertEqual(codex.check("owner/repo", 1, True), "requested")
        # The bot's request, which Codex ignored, does not stop the author asking again.
        gh.reset_mock()
        bot = [
            [
                {
                    "user": {"login": codex.ACTIONS},
                    "body": text,
                    "created_at": "2026-01-01T00:00:00Z",
                }
            ]
        ]
        gh.side_effect = [pr, bot, files, pr, {}]
        self.assertEqual(codex.check("owner/repo", 1, True), "requested")
        self.assertEqual(gh.call_args.args[-1], "body=" + text)
        # The workflow asked a minute ago: Codex may still take it up, so nothing is posted.
        gh.reset_mock()
        minute_ago = codex.datetime.now(codex.UTC) - codex.timedelta(minutes=1)
        bot[0][0]["created_at"] = minute_ago.isoformat()
        gh.side_effect = [pr, bot, files]
        self.assertEqual(codex.check("owner/repo", 1, True), "requested")
        self.assertEqual(gh.call_count, 3)
        # A push between the first read and the post: nothing is posted for the old head.
        gh.reset_mock()
        gh.side_effect = [pr, [[]], files, {**pr, "head": {"sha": "def"}}]
        self.assertEqual(codex.check("owner/repo", 1, True), "changed during check")
        self.assertFalse(
            any(
                str(arg).startswith("body=")
                for call in gh.call_args_list
                for arg in call.args
            )
        )

    def test_a_fresh_bot_request_stands_and_an_old_one_was_ignored(self):
        now = codex.datetime(2026, 1, 1, 12, 0, tzinfo=codex.UTC)
        bot = {"user": {"login": codex.ACTIONS}, "created_at": "2026-01-01T11:50:00Z"}
        self.assertTrue(codex.asked(bot, "owner", now))
        old = {**bot, "created_at": "2026-01-01T11:40:00Z"}
        self.assertFalse(codex.asked(old, "owner", now))
        self.assertTrue(codex.asked({"user": {"login": "owner"}}, "owner", now))
        # The author asked first, then the workflow runs: the author's fresh request stands.
        author = {"user": {"login": "owner"}, "created_at": "2026-01-01T11:59:30Z"}
        self.assertTrue(codex.asked(author, codex.ACTIONS, now))
        self.assertFalse(
            codex.asked(
                {**author, "created_at": "2026-01-01T11:40:00Z"}, codex.ACTIONS, now
            )
        )

    @patch.object(codex, "requester", return_value=codex.ACTIONS)
    @patch.object(codex, "gh")
    def test_the_workflow_does_not_repeat_the_authors_fresh_request(
        self, gh, _requester
    ):
        pr = {
            "state": "open",
            "draft": False,
            "head": {"sha": "abc"},
            "additions": 1,
            "deletions": 0,
        }
        files = [[{"filename": "x.py"}]]
        text = codex.request_text("abc", files[0], 1)
        seconds_ago = codex.datetime.now(codex.UTC) - codex.timedelta(seconds=20)
        author = {
            "user": {"login": "owner"},
            "body": text,
            "created_at": seconds_ago.isoformat(),
        }
        gh.side_effect = [pr, [[author]], files]
        self.assertEqual(codex.check("owner/repo", 1, True), "requested")
        self.assertEqual(gh.call_count, 3)

    @patch.object(codex, "requester", return_value=codex.ACTIONS)
    @patch.object(codex, "gh")
    def test_a_request_worded_by_another_copy_of_the_checker_stands(
        self, gh, _requester
    ):
        """The workflow runs the base branch's copy; the author's may word the focus apart."""
        pr = {
            "state": "open",
            "draft": False,
            "head": {"sha": "abc"},
            "additions": 1,
            "deletions": 0,
        }
        files = [[{"filename": "x.py"}]]
        seconds_ago = codex.datetime.now(codex.UTC) - codex.timedelta(seconds=20)
        author = {
            "user": {"login": "owner"},
            "body": codex.request_opening("abc") + " A focus this copy does not write.",
            "created_at": seconds_ago.isoformat(),
        }
        gh.side_effect = [pr, [[author]], files]
        self.assertEqual(codex.check("owner/repo", 1, True), "requested")
        self.assertEqual(gh.call_count, 3)

    @patch.object(codex, "gh")
    def test_push_during_review_check(self, gh):
        pr = {"state": "open", "draft": False, "head": {"sha": "abc"}}
        data = json.dumps(
            {
                "code_review": {
                    "commit_sha": "abc",
                    "status": "completed",
                    "has_unresolved_findings": False,
                }
            }
        )
        comments = [
            [
                {
                    "user": {"login": codex.BOT},
                    "body": f"<!-- codex-review-state:v1 {data} -->",
                }
            ]
        ]
        for request in (True, False):
            gh.side_effect = [pr, comments, {**pr, "head": {"sha": "def"}}]
            self.assertEqual(codex.check("repo", 1, request), "changed during check")
            gh.side_effect = [pr, comments, pr]
            self.assertEqual(codex.check("repo", 1, request), "reviewed")

    @patch.object(codex, "gh", return_value={"login": "someone"})
    def test_requester_is_the_bot_in_actions_and_the_account_elsewhere(self, gh):
        with patch.dict(codex.os.environ, {"GITHUB_ACTIONS": "true"}):
            self.assertEqual(codex.requester(), "github-actions[bot]")
        gh.assert_not_called()
        with patch.dict(codex.os.environ, {"GITHUB_ACTIONS": ""}):
            self.assertEqual(codex.requester(), "someone")
        gh.assert_called_once_with("user")

    @patch.object(codex, "check")
    def test_request_only_exit_codes(self, check):
        with patch("sys.argv", ["checker", "1", "--request", "--request-only"]):
            for status in ("reviewed", "requested", "running", "findings"):
                check.return_value = status
                codex.main()
            for status in ("incomplete", "changed during check", "missing", "stale"):
                check.return_value = status
                with self.assertRaises(SystemExit):
                    codex.main()

    @patch.object(review.time, "sleep")
    @patch.object(review.urllib.request, "urlopen")
    def test_nemotron_provider_errors_retry_only_on_free_routes(self, urlopen, sleep):
        for code in (400, 404, 502):
            urlopen.side_effect = [
                HTTPError("url", code, "provider", {}, None)
                if code != 502
                else io.BytesIO(b'{"error":{"code":502}}'),
                io.BytesIO(b'{"ok":true}'),
            ]
            response = review._complete(
                {
                    "model": review.NEMOTRON,
                    "max_tokens": review.MAX_OUTPUT_TOKENS,
                    "response_format": {},
                    "reasoning": {},
                },
                "test",
                free_review=True,
            )
            self.assertTrue(response["ok"])
            retry = json.loads(urlopen.call_args.args[0].data)
            self.assertEqual(retry["model"], review.NEMOTRON_FALLBACK)
            self.assertTrue(retry["model"].endswith(":free"))
            self.assertTrue(retry["model"].startswith("nvidia/"))
            self.assertEqual(retry["max_tokens"], review.MAX_OUTPUT_TOKENS)
            self.assertNotIn("reasoning", retry)
            self.assertNotIn("response_format", retry)

    def test_the_review_label_runs_the_model_the_free_retry_knows(self):
        workflow = (
            Path(__file__).parents[1] / ".github/workflows/openrouter-review.yml"
        ).read_text(encoding="utf-8")
        label = re.search(r"label\.name == 'review' && '([^']+)'", workflow)
        self.assertIsNotNone(label)
        self.assertEqual(label[1], review.NEMOTRON)

    @patch.object(review.urllib.request, "urlopen")
    def test_no_retry_for_a_non_retryable_error_in_a_200_body(self, urlopen):
        for code in (401, 402):
            urlopen.reset_mock()
            urlopen.side_effect = [
                io.BytesIO(json.dumps({"error": {"code": code}}).encode())
            ]
            with self.assertRaises(SystemExit):
                review._complete({}, "test", free_review=True)
            urlopen.assert_called_once()

    @patch.object(review.urllib.request, "urlopen")
    def test_no_retry_for_paid_requests_or_invalid_credentials(self, urlopen):
        for code, free in [(400, False), (401, True), (403, True)]:
            urlopen.reset_mock()
            urlopen.side_effect = HTTPError("url", code, "error", {}, None)
            with self.assertRaises(SystemExit):
                review._complete({}, "test", free_review=free)
            urlopen.assert_called_once()

    @patch.dict(review.os.environ, {"OPENROUTER_API_KEY": "test"})
    @patch.object(review, "_rules", return_value="rules")
    @patch.object(review.time, "sleep")
    @patch.object(review.urllib.request, "urlopen")
    def test_only_free_findings_retry_an_incomplete_read(self, urlopen, sleep, rules):
        for model, listed in [("paid", "findings"), (review.NEMOTRON, "edits")]:
            urlopen.reset_mock()
            urlopen.side_effect = http.client.IncompleteRead(b"part")
            with self.assertRaises(SystemExit):
                review.ask(model, "diff", listed=listed)
            urlopen.assert_called_once()
        urlopen.reset_mock()
        fallback = {
            "model": review.NEMOTRON_FALLBACK,
            "choices": [
                {"finish_reason": "length", "message": {"content": "partial finding"}}
            ],
        }

        class CutOff(io.BytesIO):
            """Opens fine; the body stops short when read, as a dropped upstream does."""

            def read(self, *args):
                raise http.client.IncompleteRead(b"part")

        urlopen.side_effect = [CutOff(), io.BytesIO(json.dumps(fallback).encode())]
        result = review.ask(review.NEMOTRON, "diff")
        self.assertEqual(urlopen.call_count, 2)
        self.assertIn("partial finding", result["unparsed"])
        self.assertEqual(result["review_model"], review.NEMOTRON_FALLBACK)
        self.assertEqual(
            json.loads(urlopen.call_args.args[0].data)["model"],
            review.NEMOTRON_FALLBACK,
        )

    @patch.dict(review.os.environ, {"OPENROUTER_API_KEY": "test"})
    @patch.object(review, "_rules", return_value="rules")
    @patch.object(review.urllib.request, "urlopen")
    def test_review_model_comes_from_openrouter_not_the_answer(self, urlopen, rules):
        answer = json.dumps({"findings": [], "review_model": "invented"})
        reply = {
            "model": "deepseek/deepseek-v4-pro",
            "choices": [{"finish_reason": "stop", "message": {"content": answer}}],
        }
        urlopen.return_value = io.BytesIO(json.dumps(reply).encode())
        found = review.ask("deepseek/deepseek-v4-pro", "diff")
        self.assertEqual(found["review_model"], "deepseek/deepseek-v4-pro")

    @patch.object(review, "ask")
    @patch.object(review, "pr_material", return_value="diff")
    def test_incomplete_review_keeps_report_and_usage(self, material, ask):
        with TemporaryDirectory() as folder:
            report = Path(folder) / "out.md"
            raw = Path(folder) / "raw.json"
            args = [
                "review",
                "pr",
                "--base",
                "a",
                "--head",
                "b",
                "--model",
                "m",
                "--out",
                str(report),
                "--json",
                str(raw),
            ]
            with patch("sys.argv", args):
                ask.return_value = {
                    "findings": [],
                    "unparsed": "bad",
                    "usage": {"cost": 0.95},
                }
                with self.assertRaisesRegex(SystemExit, "incomplete"):
                    review.main()
                self.assertEqual(json.loads(raw.read_text()), ask.return_value)
                self.assertIn("Review incomplete", report.read_text())
                item = {
                    "file": "a",
                    "line": 0,
                    "severity": "critical",
                    "title": "a",
                    "trigger": "b",
                    "why": "c",
                    "fix": "d",
                }
                ask.return_value = {"findings": [item], "review_model": "fallback"}
                review.main()
                self.assertIn("Reviewed commit `b`", report.read_text())
                self.assertIn("fallback review", report.read_text())
                # A level in another case is that level, not an incomplete answer.
                ask.return_value = {"findings": [{**item, "severity": " High "}]}
                review.main()
                self.assertIn("- **high** `a:0`", report.read_text())
                # A parsed finding with an empty field or an unknown severity is no clean result.
                for broken in ({"fix": ""}, {"severity": "urgent"}, {"line": None}):
                    ask.return_value = {"findings": [{**item, **broken}]}
                    with self.assertRaisesRegex(SystemExit, "incomplete"):
                        review.main()
                    self.assertTrue(report.read_text().startswith("Review incomplete"))


if __name__ == "__main__":
    unittest.main()
