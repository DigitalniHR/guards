"""Cases of pr_guard.py: each shortcut fails, the honest form passes."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pr_guard  # noqa: E402


def codes(status=(), added=None, removed=None):
    return [f.split()[0] for f in pr_guard.check(list(status), added or {}, removed or {})]


class T1(unittest.TestCase):
    def test_deleted_test_with_code_kept_fails(self):
        self.assertEqual(codes([("D", "bin/tests/sync.test.py")]), ["T1"])

    def test_deleted_with_its_code_passes(self):
        self.assertEqual(codes([("D", "bin/tests/sync.test.py"), ("D", "bin/sync.py")]), [])
        self.assertEqual(codes([("D", "skills/x/tests/test_flow.py"), ("D", "skills/x/check.py")]), [])
        self.assertEqual(codes([("D", "app/test_api.py"), ("D", "app/api.py")]), [])
        self.assertEqual(codes([("D", "bin/tests/cleaning_skills_audit.test.py"), ("D", "skills/cleaning/skills_audit.py")]), [])

    def test_rename_passes(self):
        self.assertEqual(codes([("R", "tests/new_name.test.py")]), [])


class T2(unittest.TestCase):
    def test_skip_markers_fail(self):
        # each marker is split, so this file does not trip the guard itself
        for a, b in [("@pytest.mark.", "skip(reason='x')"), ("    self.", "skipTest('later')"), ("it.", "skip('works', f)"),
                     ("describe.", "only('a', f)"), ("x", "it('b')"), ("@unittest.", "skip('flaky')"), ("pytest.", "skip('no db')")]:
            line = a + b
            self.assertEqual(codes(added={"tests/test_a.py": [line]}), ["T2"], line)

    def test_conditional_skip_passes(self):
        for a, b in [("@unittest.", "skipUnless(shutil.which('php'), 'no php')"), ("@pytest.mark.", "skipif(sys.platform == 'win32', reason='x')")]:
            self.assertEqual(codes(added={"tests/test_a.py": [a + b]}), [], a + b)

    def test_skip_in_code_file_passes(self):
        self.assertEqual(codes(added={"bin/run.py": ["if args.skip(): pass"]}), [])


class T3(unittest.TestCase):
    W = ".github/workflows/tests.yml"

    def test_switch_off_fails(self):
        for line in ["    continue-on-error: true", "        run: pytest -q || true", "    if: false", "run: pytest --ignore=tests/slow"]:
            self.assertEqual(codes(added={self.W: [line]}), ["T3"], line)

    def test_removed_test_step_fails(self):
        self.assertEqual(codes(removed={self.W: ["        run: python3 -m pytest skills"]}), ["T3"])

    def test_edited_test_step_passes(self):
        self.assertEqual(codes(added={self.W: ["run: pytest a b"]}, removed={self.W: ["run: pytest a"]}), [])

    def test_moved_test_step_passes(self):
        line = "        run: python3 -m pytest skills"
        self.assertEqual(codes(added={self.W: [line]}, removed={self.W: [line]}), [])


class S1(unittest.TestCase):
    def test_env_and_key_fail(self):
        self.assertEqual(codes([("A", "app/.env")], added={"app/.env": ["X=1"]}), ["S1"])
        self.assertEqual(codes(added={"deploy/id": ["-----BEGIN OPENSSH PRIVATE " + "KEY-----"]}), ["S1"])

    def test_env_example_passes(self):
        self.assertEqual(codes([("A", ".env.example")], added={".env.example": ["X="]}), [])


if __name__ == "__main__":
    unittest.main()
