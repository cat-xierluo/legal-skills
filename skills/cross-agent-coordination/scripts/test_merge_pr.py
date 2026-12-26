"""Offline checks for the merge command's branch policy."""

import io
import sys
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import ANY, Mock, call, patch

with patch.dict(sys.modules, {"collab_lib": Mock()}):
    import gh_git


class MergePrTests(unittest.TestCase):
    def check_merge(self, branch, pr, status):
        args = SimpleNamespace(dest=".", repo="demo/project", pr=pr, strategy=None, agent=None)
        pulls = "https://api.github.com/repos/demo/project/pulls"
        requests = []
        replies = []
        if not pr:
            requests.append(call("GET", f"{pulls}?head=demo%3A{branch}", ANY))
            replies.append((200, [{"number": 7}]))
        requests.append(call("PUT", f"{pulls}/7/merge", ANY,
                             {"merge_method": "squash", "commit_title": "Merge PR #7"}))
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
            if status == 200:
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


if __name__ == "__main__":
    unittest.main()
