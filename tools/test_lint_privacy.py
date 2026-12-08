#!/usr/bin/env python3
"""Tests for tools/lint-privacy.py. Standard library only.

Every test builds a throwaway git repository in a temp directory and runs the
linter as a subprocess, so the real repository and its local list files are
never read. Secret-shaped test values are assembled at runtime so this file
does not trip the linter itself.
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LINTER = Path(__file__).resolve().parent / "lint-privacy.py"


def git(cwd, *args):
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        cwd=cwd, check=True, capture_output=True, env=env,
    )


class LinterCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.root = Path(self.tmp)
        git(self.root, "init", "-q")
        (self.root / "tools").mkdir()
        # as in the real repository, the local list file is never tracked
        self.write(".gitignore", "tools/.privacy-institutions\n")

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def run_linter(self, *args, cwd=None):
        return subprocess.run(
            [sys.executable, str(LINTER), "--json", *args],
            cwd=cwd or self.root, capture_output=True, text=True,
        )

    def lint(self, *args):
        git(self.root, "add", "-A")
        r = self.run_linter(*args)
        return r, (json.loads(r.stdout) if r.stdout.strip().startswith("{") else None)

    def patterns(self, payload):
        return {f["pattern"] for f in payload["findings"]}


class InstitutionTests(LinterCase):
    def test_institution_file_present_flags_invented_name(self):
        self.write("tools/.privacy-institutions", "# comment\n\nVoorbeeldziekenhuis\nXQZ\n")
        self.write("a.md", "Seen at the Voorbeeldziekenhuis last year.\nAlso xqz here.\n")
        r, payload = self.lint()
        self.assertEqual(r.returncode, 1)
        hits = [f for f in payload["findings"] if f["pattern"] == "institution-name"]
        self.assertEqual({f["line"] for f in hits}, {1, 2})
        self.assertTrue(payload["institutions_file_checked"])
        self.assertNotIn("Voorbeeldziekenhuis", r.stdout)

    def test_word_boundary_kept(self):
        self.write("tools/.privacy-institutions", "XQZ\n")
        self.write("a.md", "XQZY is a different word.\n")
        r, payload = self.lint()
        self.assertEqual(r.returncode, 0)

    def test_file_absent_skips_with_notice(self):
        self.write("a.md", "Voorbeeldziekenhuis and XQZ.\n")
        git(self.root, "add", "-A")
        r = subprocess.run(
            [sys.executable, str(LINTER)], cwd=self.root, capture_output=True, text=True,
        )
        self.assertEqual(r.returncode, 0)
        self.assertIn("tools/.privacy-institutions not found", r.stdout)


class StagedTests(LinterCase):
    def test_staged_reads_blob_not_working_tree(self):
        pat = "sk-" + "proj-" + "A1b2C3d4E5f6G7h8I9j0"
        self.write("a.md", "clean line\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "init")
        self.write("a.md", "key " + pat + "\n")
        git(self.root, "add", "a.md")
        self.write("a.md", "clean again in the working tree\n")
        r = self.run_linter("--staged")
        payload = json.loads(r.stdout)
        self.assertEqual(r.returncode, 1)
        self.assertIn("credential:openai-project-key", self.patterns(payload))

    def test_staged_ignores_unstaged_dirty_working_tree(self):
        self.write("a.md", "clean line\n")
        git(self.root, "add", "-A")
        self.write("a.md", "sk-" + "proj-" + "A1b2C3d4E5f6G7h8I9j0" + "\n")
        r = self.run_linter("--staged")
        self.assertEqual(r.returncode, 0)

    def test_git_failure_is_a_hard_error(self):
        notrepo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, notrepo, ignore_errors=True)
        r = self.run_linter("--staged", cwd=notrepo)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("nothing was checked", r.stderr)


def load_module():
    spec = importlib.util.spec_from_file_location("lp", LINTER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class NonAsciiAndWalkTests(LinterCase):
    def test_non_ascii_filename_scanned_staged_and_default(self):
        self.write("caf\u00e9.md", "date of birth: 03." + "04.1980\n")
        git(self.root, "add", "-A")
        for args in (["--staged"], []):
            r = self.run_linter(*args)
            self.assertEqual(r.returncode, 1, args)
            self.assertIn("date-of-birth", self.patterns(json.loads(r.stdout)), args)

    def test_unreadable_staged_blob_exits_2(self):
        self.write("a.md", "clean\n")
        git(self.root, "add", "-A")
        mod = load_module()
        mod.read_staged_blob = lambda root, rel: None
        old = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, old)
        import contextlib
        import io
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = mod.main(["--staged"])
        self.assertEqual(code, 2)
        self.assertIn("could not read the staged content of", err.getvalue())

    def test_walk_files_excludes_local_lists(self):
        self.write("tools/.privacy-names", "x\n")
        self.write("tools/.privacy-institutions", "x\n")
        self.write("a.md", "x\n")
        names = {p.name for p in load_module().walk_files(self.root)}
        self.assertIn("a.md", names)
        self.assertNotIn(".privacy-names", names)
        self.assertNotIn(".privacy-institutions", names)


class DetectorTests(LinterCase):
    def test_degree_birth_notation_with_names_starting_c_or_f(self):
        for name in ("Frank", "Charlotte"):
            self.write("a.md", "\u00b0 " + name + " 12/03/" + "1978\n")
            r, payload = self.lint()
            self.assertIn("date-of-birth", self.patterns(payload), name)

    def test_temperature_f_unflagged(self):
        self.write("a.md", "On 2026-01-02 it was 98.6\u00b0F.\n")
        r, payload = self.lint()
        self.assertNotIn("date-of-birth", self.patterns(payload))

    def test_mask_reveals_one_char(self):
        mod = load_module()
        self.assertEqual(mod.mask("abcdefgh"), "a*******")
        self.assertEqual(mod.mask("abcd"), "****")

    def test_dot_date_near_dob_keyword(self):
        self.write("a.md", "date of birth: 03." + "04.1980\n")
        r, payload = self.lint()
        self.assertIn("date-of-birth", self.patterns(payload))

    def test_dot_date_without_keyword_not_flagged(self):
        self.write("a.md", "released 03.04.1980\n")
        r, payload = self.lint()
        self.assertNotIn("date-of-birth", self.patterns(payload))

    def test_temperature_near_date_not_flagged(self):
        self.write("a.md", "On 2026-01-02 the skin was 37 °C and 36°C.\n")
        r, payload = self.lint()
        self.assertNotIn("date-of-birth", self.patterns(payload))

    def test_degree_sign_birth_notation_still_flagged(self):
        self.write("a.md", "° 2026-" + "01-02\n")
        r, payload = self.lint()
        self.assertIn("date-of-birth", self.patterns(payload))

    def test_new_credential_forms(self):
        body = "A1b2C3d4E5f6G7h8I9j0"
        self.write("a.md", "\n".join([
            "k1 " + "sk-" + "ant-" + "api03-" + body,
            "k2 " + "sk-" + "proj-" + body,
            "k3 " + "AI" + "za" + "Sy" + body + "abcdefgh",
        ]) + "\n")
        r, payload = self.lint()
        self.assertEqual(
            self.patterns(payload) & {
                "credential:anthropic-key", "credential:openai-project-key",
                "credential:google-api-key",
            },
            {"credential:anthropic-key", "credential:openai-project-key",
             "credential:google-api-key"},
        )

    def test_mixed_case_username_path(self):
        self.write("a.md", "see " + "/Us" + "ers/" + "Jo.Smith-2" + "/work/x\n")
        r, payload = self.lint()
        self.assertIn("leaky-path", self.patterns(payload))


if __name__ == "__main__":
    unittest.main()
