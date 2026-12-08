"""Offline tests for verify-citations.py. Standard library only, no network.

Run from the repo root:  python3 -m unittest tools/test_verify_citations.py

The registries are never contacted: tests replace urllib.request.urlopen or
the module's http_get with canned responses.
"""

import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("verify_citations", HERE / "verify-citations.py")
vc = importlib.util.module_from_spec(_spec)
sys.modules["verify_citations"] = vc
_spec.loader.exec_module(vc)


def ids_of(text, id_type="pmid"):
    return [i.normalised for i in vc.extract_identifiers("t.md", text) if i.id_type == id_type]


def esummary_body(uid, title="A paper", pubtype=None):
    rec = {"title": title + ".", "source": "J", "pubdate": "2020 Jan",
           "authors": [{"name": "Doe J"}], "pubtype": pubtype or ["Journal Article"]}
    return json.dumps({"result": {"uids": [uid], uid: rec}}).encode()


def run_main(md_text, http_get, extra_args=(), env=None):
    """Run main() on one markdown file with a fake http_get. Returns (code, out, err)."""
    with tempfile.TemporaryDirectory() as d:
        md = Path(d) / "brief.md"
        md.write_text(md_text, encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        argv = [str(md), "--no-cache", *extra_args]
        patched_env = {"NCBI_API_KEY": "", **(env or {})}
        with mock.patch.object(vc, "http_get", http_get), \
                mock.patch.dict(os.environ, patched_env), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = vc.main(argv)
        return code, out.getvalue(), err.getvalue()


class PmidLists(unittest.TestCase):
    def test_plural_list_from_e07(self):
        line = ("- Monochromatic infrared energy is **not** superior to sham in diabetic "
                "neuropathy across three double-blind trials (PMIDs 16306551, 17977931, "
                "18579924), and is nationally non-covered by CMS.")
        self.assertEqual(ids_of(line), ["16306551", "17977931", "18579924"])

    def test_and_list_from_e08(self):
        line = "- Full texts of PMIDs 33856424, 38739062 and 28336454 are paywalled, so blinding"
        self.assertEqual(ids_of(line), ["33856424", "38739062", "28336454"])

    def test_semicolon_separated_singulars_from_e07(self):
        line = ("Positive, uncontrolled or weakly controlled: PMID 15251618; Leonard et al., "
                "*Diabetes Care* 2004;27(1):168-72, PMID 14693984; PMID 15778471; PMID 16504836. "
                "Note that even Leonard's positive trial found no benefit.")
        self.assertEqual(ids_of(line),
                         ["15251618", "14693984", "15778471", "16504836"])

    def test_two_with_and_from_e10(self):
        line = "PMIDs 38429522 and 41055971 include brainstem nuclei at usable resolution is"
        self.assertEqual(ids_of(line), ["38429522", "41055971"])

    def test_forms(self):
        self.assertEqual(ids_of("PMIDs 11111, 22222, and 33333."), ["11111", "22222", "33333"])
        self.assertEqual(ids_of("PMID 11111, 22222"), ["11111", "22222"])
        self.assertEqual(ids_of("PMID 11111 and 22222"), ["11111", "22222"])

    def test_list_stops_at_year_page_or_n(self):
        self.assertEqual(ids_of("PMID 24704366, 2019"), ["24704366"])
        self.assertEqual(ids_of("PMIDs 11111, 22222, 2019;10:5-9"), ["11111", "22222"])
        self.assertEqual(ids_of("PMID 11111, n=120, 22222"), ["11111"])
        self.assertEqual(ids_of("PMID 11111, 1234 patients"), ["11111"])
        self.assertEqual(ids_of("PMID 11111 and 123456789012"), ["11111"])

    def test_unrelated_numbers_after_a_pmid_are_not_list_members(self):
        for line in ("PMID 1234567, 20000 patients",
                     "PMID 1234567 and 10000 steps",
                     "PMIDs 1234567, 12345 participants",
                     "PMID 1234567, 12345-12350",
                     "PMID 1234567, 2345678 mice",
                     "PMID 1234567, 12345\u201312350",
                     "PMID 1234567, 12.5, 23456.7"):
            self.assertEqual(ids_of(line), ["1234567"], line)

    def test_list_end_punctuation_is_accepted(self):
        for tail in (")", "]", ";", ".", "|", ""):
            self.assertEqual(ids_of(f"PMID 1234567, 22222{tail}"), ["1234567", "22222"], tail)

    def test_nine_digit_pmid_is_not_extracted(self):
        self.assertEqual(ids_of("PMID 123456789"), [])

    def test_wrapped_list_from_e10(self):
        text = ("programme, and on placebo as much as on the active drug (PMIDs 27412526,\n"
                "34895019, 37994185). **Reading:** the second pattern\n")
        got = [(i.line, i.normalised) for i in vc.extract_identifiers("t.md", text)
               if i.id_type == "pmid"]
        self.assertEqual(got, [(1, "27412526"), (2, "34895019"), (2, "37994185")])

    def test_wrapped_list_from_e08(self):
        text = ("Against these sit small positive trials (PMIDs 32269109, 25572279, 35893347,\n"
                "39308135). **None of the positive sham trials reports a between-group effect\n")
        got = [(i.line, i.normalised) for i in vc.extract_identifiers("t.md", text)
               if i.id_type == "pmid"]
        self.assertEqual(got, [(1, "32269109"), (1, "25572279"), (1, "35893347"),
                               (2, "39308135")])

    def test_wrap_after_and_and_no_wrap_without_a_trailing_comma(self):
        self.assertEqual(ids_of("PMIDs 11111, 22222 and\n33333)."), ["11111", "22222", "33333"])
        self.assertEqual(ids_of("PMID 11111\n22222 patients"), ["11111"])
        self.assertEqual(ids_of("PMID 11111,\n2019 was the year"), ["11111"])
        self.assertEqual(ids_of("PMID 11111,\n22222 patients"), ["11111"])

    def test_column_and_context_point_at_each_id(self):
        line = "x (PMIDs 11111, 22222)"
        got = vc.extract_identifiers("t.md", line)
        self.assertEqual([line[i.col:i.end] for i in got], ["11111", "22222"])

    def test_pmcid_lists_were_never_affected(self):
        # PMC_RE is a bare token pattern, so a list yields every member.
        text = "PMC7669706, PMC12222022, PMC6692908 and PMC9643723"
        self.assertEqual(ids_of(text, "pmcid"),
                         ["7669706", "12222022", "6692908", "9643723"])


class PossiblePmidWarning(unittest.TestCase):
    def possible(self, text):
        return [(i.line, i.normalised) for i in vc.extract_identifiers("t.md", text)
                if i.id_type == "possible_pmid"]

    def test_rejected_seven_digit_number_is_flagged(self):
        text = "PMIDs 1234567, 7654321 (2019)"
        self.assertEqual(ids_of(text), ["1234567"])
        self.assertEqual(self.possible(text), [(1, "7654321")])

    def test_after_and_with_n_equals(self):
        text = "PMIDs 16306551, 17977931 and n = 152"
        self.assertEqual(ids_of(text), ["16306551"])
        self.assertEqual(self.possible(text), [(1, "17977931")])
        text = "PMIDs 16306551, 17977931 [UNVERIFIED], 18579924 and n = 152"
        # 17977931 is followed by a marker, so it is the rejected one.
        self.assertEqual(ids_of(text), ["16306551"])
        self.assertEqual(self.possible(text), [(1, "17977931")])

    def test_five_and_six_digit_counts_stay_silent(self):
        self.assertEqual(self.possible("PMID 1234567, 20000 patients"), [])
        self.assertEqual(self.possible("PMID 1234567, 123456 patients"), [])

    def test_seven_digit_noun_case_warns(self):
        self.assertEqual(self.possible("PMID 1234567, 2345678 mice"), [(1, "2345678")])

    def test_wrapped_rejected_number_is_flagged_at_its_own_line(self):
        text = "PMIDs 1234567,\n7654321 (2019)"
        self.assertEqual(self.possible(text), [(2, "7654321")])

    def test_it_is_a_warning_never_looked_up_and_never_fails(self):
        calls = []

        def get(url, headers, limiter, timeout):
            calls.append(url)
            return 200, esummary_body("1234567")

        code, out, _ = run_main("PMIDs 1234567, 7654321 (2019)\n", get)
        self.assertEqual(code, 0)
        self.assertIn("possible PMID not checked", out)
        self.assertEqual(len(calls), 1)
        self.assertIn("1234567", calls[0])

    def test_marker_is_not_stolen_by_a_possible_pmid(self):
        text = "PMID 1234567, 7654321 (x) [UNVERIFIED]"
        flags = {i.normalised: i.expected_unverified
                 for i in vc.extract_identifiers("t.md", text)}
        self.assertTrue(flags["1234567"])


class UnverifiedScope(unittest.TestCase):
    def flags(self, line):
        return {i.normalised: i.expected_unverified
                for i in vc.extract_identifiers("t.md", line)}

    def test_marker_covers_only_the_nearest_identifier(self):
        line = "PMID 11111 is broken but PMID 22222 `[UNVERIFIED]` is flagged"
        self.assertEqual(self.flags(line), {"11111": False, "22222": True})

    def test_marker_before_identifier(self):
        line = "`[UNVERIFIED]` PMID 22222 and, much later, PMID 11111"
        self.assertEqual(self.flags(line), {"22222": True, "11111": False})

    def test_tie_goes_to_the_identifier_before(self):
        line = "PMID 11111 [UNVERIFIED] PMID 22222"
        self.assertEqual(self.flags(line), {"11111": True, "22222": False})

    def test_marker_far_from_everything_applies_to_nothing(self):
        line = "PMID 11111 " + "x" * 200 + " [UNVERIFIED]"
        self.assertEqual(self.flags(line), {"11111": False})

    def test_marker_does_not_leak_across_lines(self):
        text = "PMID 11111\n[UNVERIFIED] only text here\nPMID 22222"
        self.assertEqual(self.flags(text), {"11111": False, "22222": False})


class StrictNetwork(unittest.TestCase):
    MD = "Cited (PMID 12345678).\n"

    def test_malformed_response_warns_by_default_and_fails_when_strict(self):
        def bad(url, headers, limiter, timeout):
            return 200, b"<html>not json</html>"

        code, out, _ = run_main(self.MD, bad)
        self.assertEqual(code, 0)
        self.assertIn("warn", out)
        code, out, _ = run_main(self.MD, bad, ["--strict-network"])
        self.assertEqual(code, 1)
        self.assertIn("FAIL", out)

    def test_unexpected_shape_is_promoted_too(self):
        def shape(url, headers, limiter, timeout):
            return 200, json.dumps({"nothing": 1}).encode()

        self.assertEqual(run_main(self.MD, shape, ["--strict-network"])[0], 1)

    def test_a_clean_not_found_fails_regardless(self):
        def nf(url, headers, limiter, timeout):
            return 200, json.dumps({"result": {"uids": []}}).encode()

        self.assertEqual(run_main(self.MD, nf)[0], 1)


class Retraction(unittest.TestCase):
    def pubmed(self, pubtype):
        def get(url, headers, limiter, timeout):
            return 200, esummary_body("12345678", pubtype=pubtype)
        return get

    def test_retracted_pubmed_record_warns_not_fails(self):
        code, out, _ = run_main("Cited (PMID 12345678).\n", self.pubmed(["Retracted Publication"]))
        self.assertEqual(code, 0)
        self.assertIn("RETRACTED", out)
        self.assertIn("warn", out)

    def test_retraction_is_added_to_an_existing_warning(self):
        md = "Cited (PMID 12345678) [UNVERIFIED], see note.\n"
        code, out, _ = run_main(md, self.pubmed(["Retracted Publication"]))
        self.assertEqual(code, 0)
        self.assertIn("resolves despite [UNVERIFIED]", out)
        self.assertIn("also RETRACTED", out)

    def test_tag_on_the_line_acknowledges_it(self):
        code, out, _ = run_main("Cited (PMID 12345678) [RETRACTED], see note.\n",
                                self.pubmed(["Retracted Publication"]))
        self.assertEqual(code, 0)
        self.assertNotIn("RETRACTED per", out)

    def test_normal_record_is_ok(self):
        _, out, _ = run_main("Cited (PMID 12345678).\n", self.pubmed(["Journal Article"]))
        self.assertNotIn("RETRACTED", out)

    def test_crossref_updated_by_retraction(self):
        self.assertTrue(vc.crossref_is_retracted({"updated-by": [{"type": "retraction"}]}))
        self.assertTrue(vc.crossref_is_retracted({"relation": {"is-retracted-by": []}}))
        self.assertFalse(vc.crossref_is_retracted({"updated-by": [{"type": "correction"}]}))
        # update-to sits on the notice itself, not on the retracted paper.
        self.assertFalse(vc.crossref_is_retracted({"update-to": [{"type": "retraction"}]}))

    def test_retracted_flag_survives_the_cache_round_trip(self):
        r = vc.ResolveResult(ok=True, title="t", retracted=True)
        self.assertTrue(vc.cache_entry_to_result(vc.result_to_cache_entry(r)).retracted)
        # An older cached success has no such key and still loads as ok.
        old = vc.cache_entry_to_result({"ok": True, "title": "t"})
        self.assertTrue(old.ok)
        self.assertFalse(old.retracted)


class HttpBehaviour(unittest.TestCase):
    def limiter(self):
        return vc.RateLimiter(1000.0)

    def http_error(self, code, retry_after=None):
        hdrs = {"Retry-After": retry_after} if retry_after else {}
        return urllib.error.HTTPError("https://x.test/", code, "x", hdrs, io.BytesIO(b""))

    def test_retry_after_is_capped(self):
        sleeps = []
        with mock.patch.object(vc.urllib.request, "urlopen",
                               side_effect=self.http_error(429, "99999")), \
                mock.patch.object(vc.time, "sleep", side_effect=sleeps.append):
            with self.assertRaises(vc.NetworkError):
                vc.http_get("https://x.test/", {}, self.limiter(), 1.0)
        self.assertTrue(sleeps)
        self.assertLessEqual(max(sleeps), vc.MAX_RETRY_AFTER)

    def test_403_is_unreachable_not_a_resolution_failure(self):
        with mock.patch.object(vc.urllib.request, "urlopen", side_effect=self.http_error(403)), \
                mock.patch.object(vc.time, "sleep"):
            with self.assertRaises(vc.NetworkError):
                vc.http_get("https://x.test/", {}, self.limiter(), 1.0)
        with mock.patch.object(vc.urllib.request, "urlopen", side_effect=self.http_error(403)), \
                mock.patch.object(vc.time, "sleep"):
            result = vc.resolve_pmid("1", {"eutils.ncbi.nlm.nih.gov": self.limiter()}, {}, 1.0, None)
        self.assertTrue(result.unreachable)
        self.assertFalse(result.ok)

    def test_403_result_is_flagged_unreachable_and_never_cached(self):
        def refused(url, headers, limiter, timeout):
            raise vc.NetworkError("HTTP 403 (access refused)")

        with tempfile.TemporaryDirectory() as d:
            cache = vc.Cache(Path(d) / "c.json", enabled=True)
            ident = vc.extract_identifiers("t.md", "PMID 12345678")
            with mock.patch.object(vc, "http_get", refused):
                results = vc.resolve_all(ident, cache, {"eutils.ncbi.nlm.nih.gov": self.limiter()},
                                         {}, 1.0, 1, None)
            (res,) = results.values()
            self.assertTrue(res.unreachable)
            self.assertEqual(cache.data, {})

    def test_arxiv_uses_https(self):
        seen = []

        def get(url, headers, limiter, timeout):
            seen.append(url)
            return 200, b"<feed xmlns='http://www.w3.org/2005/Atom'/>"

        with mock.patch.object(vc, "http_get", get):
            vc.resolve_arxiv("2404.13076", {"export.arxiv.org": self.limiter()}, {}, 1.0)
        self.assertTrue(seen[0].startswith("https://export.arxiv.org/"))


class CacheSave(unittest.TestCase):
    def test_save_is_atomic_and_leaves_no_temp_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "c.json"
            cache = vc.Cache(path, enabled=True)
            cache.put("pmid:1", {"ok": True})
            cache.save()
            self.assertEqual(json.loads(path.read_text())["pmid:1"]["ok"], True)
            self.assertEqual([p.name for p in Path(d).iterdir()], ["c.json"])

    def test_oserror_on_save_is_reported_not_swallowed_and_does_not_raise(self):
        with tempfile.TemporaryDirectory() as d:
            cache = vc.Cache(Path(d) / "missing-dir" / "c.json", enabled=True)
            cache.put("pmid:1", {"ok": True})
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                cache.save()
            self.assertIn("could not save citation cache", err.getvalue())


class KeyRedaction(unittest.TestCase):
    KEY = "SECRETKEY0123456789abcdef"

    def test_redact_removes_query_parameter(self):
        url = f"https://eutils.ncbi.nlm.nih.gov/x?db=pubmed&api_key={self.KEY}&retmode=json"
        self.assertNotIn(self.KEY, vc.redact(url))
        self.assertIn("api_key=REDACTED", vc.redact(url))

    def test_redact_removes_the_literal_key_from_the_environment(self):
        with mock.patch.dict(os.environ, {"NCBI_API_KEY": self.KEY}):
            self.assertNotIn(self.KEY, vc.redact(f"connection reset ({self.KEY})"))

    def test_nothing_printed_by_a_failing_run_contains_the_key(self):
        def urlopen(req, timeout=None):
            raise urllib.error.URLError(f"failed for {req.full_url}")

        with mock.patch.object(vc.urllib.request, "urlopen", urlopen), \
                mock.patch.object(vc.time, "sleep"):
            # Real http_get, real resolver, key in the URL, error text echoing it.
            with tempfile.TemporaryDirectory() as d:
                md = Path(d) / "b.md"
                md.write_text("Cited (PMID 12345678).\n", encoding="utf-8")
                out, err = io.StringIO(), io.StringIO()
                with mock.patch.dict(os.environ, {"NCBI_API_KEY": self.KEY}), \
                        contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = vc.main([str(md), "--no-cache", "--strict-network"])
                    code_json = vc.main([str(md), "--no-cache", "--json"])
        self.assertEqual(code, 1)
        self.assertIn("UNREACHABLE", out.getvalue())
        self.assertNotIn("after 3 attempts (HTTP 403", out.getvalue())
        self.assertNotIn(self.KEY, out.getvalue())
        self.assertNotIn(self.KEY, err.getvalue())
        self.assertEqual(code_json, 0)


if __name__ == "__main__":
    unittest.main()
