"""Checks on the browser JavaScript that need no browser.

Pure helpers are cut out of the static files between marker comments and run with a
locally installed Node, if there is one. Without Node these tests are skipped; nothing
is downloaded or installed.
"""
import json
import re
import shutil
import subprocess
import unittest

from app import core

NODE = shutil.which("node")
STATIC_JS = sorted((core.ROOT / "app").glob("static*/*.js"))


def extract(path, name):
    src = path.read_text()
    m = re.search(rf"// {name}:start.*?\n(.*?)// {name}:end", src, re.S)
    if not m:
        raise AssertionError(f"{name} markers not found in {path}")
    return m.group(1)


def run_node(code):
    out = subprocess.run([NODE, "-e", code], capture_output=True, text=True, timeout=30, check=True)
    return json.loads(out.stdout)


class TestStaticJsOffline(unittest.TestCase):
    def test_no_absolute_urls_in_any_static_script(self):
        # test_core only scans app.js; the redesign added design.js and grade.js.
        self.assertTrue(STATIC_JS)
        for p in STATIC_JS:
            self.assertNotRegex(p.read_text(), r"https?://", p)


@unittest.skipUnless(NODE, "node not installed; pure JS helpers not exercised")
class TestQueueLabel(unittest.TestCase):
    def test_counter_never_runs_past_the_queue(self):
        fn = extract(core.ROOT / "app" / "static" / "app.js", "queueLabel")
        cases = [[0, 0], [0, 10], [9, 10], [10, 10], [11, 10], [1, 1]]
        got = run_node(fn + f"console.log(JSON.stringify({json.dumps(cases)}.map(([q,n])=>queueLabel(q,n))))")
        self.assertEqual(got, ["Nothing left to grade.", "1 of 10", "10 of 10",
                               "End of queue (10 items)", "End of queue (10 items)", "End of queue (1 item)"])


SINGLE_FLIGHT_PROBE = """
(async () => {
  let calls = 0, release;
  const button = {disabled: false};
  const save = singleFlight(() => { calls++; return new Promise((r) => (release = r)); }, button);
  const first = save(); save(); save();            // double/triple click while pending
  const whilePending = {calls, disabled: button.disabled};
  release(); await first;
  const afterDone = {calls, disabled: button.disabled};
  await (save(), release(), Promise.resolve());     // a later, separate click still works
  const failing = singleFlight(async () => { calls++; throw new Error("x"); }, button);
  await failing().catch(() => {}); await failing().catch(() => {});  // errors release the lock
  console.log(JSON.stringify({whilePending, afterDone, total: calls, finalDisabled: button.disabled}));
})();
"""


@unittest.skipUnless(NODE, "node not installed; pure JS helpers not exercised")
class TestSaveIsSingleFlight(unittest.TestCase):
    """A double click on Save must not submit the same grade twice (main app and standalone grader)."""

    def check(self, path):
        got = run_node(extract(path, "singleFlight") + SINGLE_FLIGHT_PROBE)
        self.assertEqual(got, {"whilePending": {"calls": 1, "disabled": True},
                               "afterDone": {"calls": 1, "disabled": False},
                               "total": 4, "finalDisabled": False})

    def test_main_app_save(self):
        self.check(core.ROOT / "app" / "static" / "app.js")

    def test_standalone_grader_save(self):
        self.check(core.ROOT / "app" / "static_grader" / "grade.js")

    def test_save_handlers_use_the_guard(self):
        for path in (core.ROOT / "app" / "static" / "app.js", core.ROOT / "app" / "static_grader" / "grade.js"):
            self.assertRegex(path.read_text(), r'\$\("#saveGrade"\)\.onclick = singleFlight\(', path)


if __name__ == "__main__":
    unittest.main()
