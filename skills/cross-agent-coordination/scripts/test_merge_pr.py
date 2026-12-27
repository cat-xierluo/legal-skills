"""Offline checks for PR selection and branch preservation."""

import io
import sys
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import ANY, Mock, call, patch

with patch.dict(sys.modules, {"collab_lib": Mock()}):
    import gh_git


class MergePrTests(unittest.TestCase):
    def check_merge(self, branch, pr, status, *, lookup_reply=None, expected_pr=7):
        args = SimpleNamespace(dest=".", repo="demo/project", pr=pr, strategy=None, agent=None)
        pulls = "https://api.github.com/repos/demo/project/pulls"
        requests = []
        replies = []
        if not pr:
            requests.append(call("GET", f"{pulls}?head=demo%3A{branch}", ANY))
            replies.append(lookup_reply if lookup_reply is not None else (200, [{"number": 7}]))
        if expected_pr is None:
            replies.append(AssertionError("Unexpected request after PR lookup"))
        else:
            requests.append(call("PUT", f"{pulls}/{expected_pr}/merge", ANY,
                                 {"merge_method": "squash", "commit_title": f"Merge PR #{expected_pr}"}))
            replies.append((status, {"merged": status == 200}))

        api = Mock(side_effect=replies)
        capture = Mock(return_value=branch)
        git_write = Mock()
        processes = Mock()
        with patch.multiple(
            gh_git, resolve_identity=Mock(return_value={"id": "demo"}), get_token=Mock(),
            parse_repo=Mock(return_value=("demo", "project")), github_api=api,
            capture=capture, git_with_token=git_write, subprocess=processes,
        ), redirect_stdout(io.StringIO()):
            if expected_pr is None:
                with self.assertRaisesRegex(SystemExit, "--pr"):
                    gh_git.cmd_merge_pr(args)
            elif status == 200:
                gh_git.cmd_merge_pr(args)
            else:
                with self.assertRaises(SystemExit) as failure:
                    gh_git.cmd_merge_pr(args)
                self.assertEqual(failure.exception.code, status)

        self.assertEqual(api.call_args_list, requests)
        git_write.assert_not_called()
        self.assertEqual(processes.mock_calls, [])
        lookup = call(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=ANY)
        self.assertEqual(capture.call_args_list, [] if pr else [lookup])

    def test_explicit_pr_preserves_checkout(self):
        for branch in ("main", "unrelated"):
            for status in (200, 409):
                with self.subTest(branch=branch, status=status):
                    self.check_merge(branch, "7", status)

    def test_implicit_pr_only_reads_branch_for_lookup(self):
        for status in (200, 409):
            with self.subTest(status=status):
                self.check_merge("topic", None, status)

    def test_ambiguous_lookup_stops_in_either_order(self):
        first = {"number": 81, "base": {"ref": "main"}}
        second = {"number": 83, "base": {"ref": "release"}}
        for body in ([first, second], [second, first], [first, first], [first, {}]):
            with self.subTest(body=body):
                self.check_merge("topic", None, 200, lookup_reply=(200, body), expected_pr=None)
        self.check_merge("topic", "83", 200, expected_pr=83)

    def test_invalid_lookup_stops_before_merge(self):
        for body in (None, [], {"number": 7}, [None], [{}]):
            with self.subTest(body=body):
                self.check_merge("topic", None, 200, lookup_reply=(200, body), expected_pr=None)
        for number in (None, True, False, 0, -1, 7.0, "7"):
            with self.subTest(number=number):
                self.check_merge("topic", None, 200, lookup_reply=(200, [{"number": number}]),
                                 expected_pr=None)
        self.check_merge("topic", None, 200, lookup_reply=(503, [{"number": 7}]), expected_pr=None)


if __name__ == "__main__":
    unittest.main()
