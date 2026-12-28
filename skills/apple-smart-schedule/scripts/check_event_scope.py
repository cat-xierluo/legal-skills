"""Exercise the Bash interface and inspect the generated queries without running osascript."""
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import unittest


def invoke(script, *args, failure=False):
    source = Path(__file__).with_name(script).read_text()
    # Only the argument/date parser runs. Capture the AppleScript as inert text.
    before, call = source.split("/usr/bin/osascript - ")
    assert call.endswith("\nAPPLESCRIPT\n") and call.count("\nAPPLESCRIPT\n") == 1
    assert "osascript" not in "\n".join(line for line in before.splitlines() if not line.startswith("#"))
    before = before.replace("python3 - ", "python3 -IBS - ")
    mock = """capture() {
    python3 -IBS -c 'import json,sys;print(json.dumps([sys.argv[1:],sys.stdin.read()]))' "$@"
    return %d
}
""" % (7 if failure else 0)
    return subprocess.run(["/bin/bash", "--noprofile", "--norc", "-c",
                           mock + before + "capture " + call, script, *args],
                          env={"PATH": str(Path(sys.executable).parent), "LC_ALL": "C",
                               "HOME": os.environ["HOME"], "TMPDIR": os.environ["TMPDIR"]},
                          capture_output=True, text=True, timeout=10)


class EventScope(unittest.TestCase):
    def update(self, mode, key):
        proc = invoke("update_event.sh", "--calendar", 'Work "A"', mode, key, "New", "-", "-", "-", "x\ny")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        args, script = json.loads(proc.stdout)
        self.assertEqual(args, ['Work "A"', mode[2:], key, "New", "-", "x\ny"])
        self.assertNotIn(key, script)
        self.assertIn("set startSet to 0", script)
        self.assertIn("set notesSet to 1", script)
        return script

    def test_unscoped_and_invalid_calls_never_reach_query(self):
        for args in [(), ("Meeting", "New"), ("--calendar", "ALL", "--uid", "id"),
                     ("--calendar", "Work", "--auto", "id"), ("--calendar", "", "--uid", "id"),
                     ("--calendar", "Work", "--title", " ")]:
            proc = invoke("update_event.sh", *args)
            self.assertEqual((proc.returncode, proc.stdout), (2, ""), args)

    def test_non_uuid_uid_only_queries_the_named_calendar(self):
        script = self.update("--uid", "event-42@example.invalid")
        before, write = script.split("set start date of e to sd")
        self.assertNotIn("in calendars", before)
        self.assertNotIn("try", before)
        guards = ["every calendar whose name is calName", "(count of calList) is not 1 then error",
                  "set c to item 1 of calList", "(writable of c) is not true then error",
                  'if modeStr is "uid" then', "every event of c whose uid is keyStr",
                  'else if modeStr is "title" then', "every event of c whose summary contains keyStr",
                  'return "NOT_FOUND"', "(count of matchEvents) > 1 then", "return msg",
                  "set e to item 1 of matchEvents", "(uid of e) is not keyStr then error"]
        offsets = [before.index(guard) for guard in guards]
        self.assertEqual(offsets, sorted(offsets))
        self.assertEqual(before.count("every event"), 2)
        self.assertIn("set summary of e to titleStr", write)

    def test_scoped_uid_query_with_shared_calendar_fixture(self):
        # Resolve the emitted argument bindings against two synthetic calendars.
        # This checks the query contract only, without interpreting AppleScript.
        calendars = {"Work": {"a": "work"}, "Shared": {"a": "shared", "b": "shared only"}}
        for uid in ("a", "b"):
            proc = invoke("update_event.sh", "--calendar", "Work", "--uid", uid, "changed")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            args, script = json.loads(proc.stdout)
            bindings = re.search(r"set \{([^}]+)\} to argv", script).group(1).split(", ")
            values = dict(zip(bindings, args))
            self.assertEqual(values["modeStr"], "uid")
            cal = re.search(r"every calendar whose name is (\w+)", script).group(1)
            key = re.search(r"every event of c whose uid is (\w+)", script).group(1)
            events = calendars[values[cal]]
            if values[key] in events:
                events[values[key]] = values["titleStr"]
            else:
                self.assertIn('if (count of matchEvents) is 0 then return "NOT_FOUND"', script)
        self.assertEqual(calendars["Work"], {"a": "changed"})
        self.assertEqual(calendars["Shared"], {"a": "shared", "b": "shared only"})

    def test_uuid_shaped_title_remains_title_and_window_is_preserved(self):
        script = self.update("--title", "00000000-0000-0000-0000-000000000001")
        self.assertEqual(script.count("start date is greater than or equal to d1"), 2)
        self.assertEqual(script.count("start date is less than or equal to d2"), 2)

    def test_failure_propagates_without_fallback(self):
        for cmd in [("update_event.sh", "--calendar", "Work", "--uid", "event-42"),
                    ("find_event.sh", "Work", "2026-12-26")]:
            proc = invoke(*cmd, failure=True)
            self.assertEqual(proc.returncode, 7, proc.stderr)
            _, script = json.loads(proc.stdout)
            self.assertIn("(count of calList) is not 1 then error", script)
            self.assertNotIn("end try", script)


if __name__ == "__main__":
    unittest.main()
