# tools

Standard library Python and bash. No pip dependencies, so this runs on a bare
CI runner and on a laptop with no virtualenv.

`panel.sh`, `review.sh`, `tally.py` and `lint-conjecture.py` are kept as
historical tooling under D-004 (`ledger/DECISIONS.md`); the programme that used
them is closed and they are not maintained.

| Tool | What it does |
|---|---|
| `review.sh` | One gate, one model, one verdict. Verifies routing before spending a token and stamps what the router said into the output. |
| `panel.py` | Selects a review panel under a hard lab-diversity constraint. |
| `panel.sh` | Runs a conjecture through all gates then a panel vote, then tallies. |
| `tally.py` | Applies the scoring rules in EPISTEMICS.md to a panel run. |
| `verify-citations.py` | Resolves every DOI, PMID, PMCID, arXiv id and NCT number against a real registry. |
| `lint-conjecture.py` | Structural linter. Rejects a conjecture that does not say what would refute it. |
| `lint-privacy.py` | Backstop for the privacy firewall in ETHICS.md. |
| `lint-evidence.py` | Structural linter for `evidence/`: index rows, Source status tags, dated corrections. |
| `new-requesty-key.sh` | Mints a project-scoped router key with its own monthly budget. |

## Setup

    cp .env.example .env && $EDITOR .env

`REQUESTY_API_KEY` is the only required value. `.env` is gitignored and every
tool reads it the same way, so the two never disagree about which key is in
play.

For a project-scoped key with its own spending cap:

    tools/new-requesty-key.sh "pain-as-information" 25

That needs a key with `manage` permission, which is separate from a key that
can call completions. If yours cannot, the script says so and gives the one
manual step. See the note at the top of the script.

## Running a conjecture

    tools/panel.sh conjectures/C-001-whatever.md

That lints, verifies citations, assembles a panel, runs eight gates rotated
across five laboratories, runs a five-lab vote, and writes everything to
`pipeline/reviews/<id>/<timestamp>/`. Roughly thirteen model calls.

Useful flags:

    --dry-run                 assemble the panel and stop, spending nothing
    --size 3                  smaller and cheaper panel
    --exclude-lab anthropic   drop a laboratory entirely
    --gates "00-triage"       run one gate
    --rivals conjectures/C-002-other.md    add a candidate to the ballot

`--exclude-lab` is how you avoid self-review. A model must never grade its own
hypothesis, and self-preference bias is measured rather than theoretical
(arXiv:2404.13076). If a conjecture was drafted with help from a model, exclude
that model's laboratory from its panel.

`--rivals` is the mechanism behind the anti-sycophancy design. The ballot
presents every candidate unattributed, ordered by a content hash rather than by
authorship, so there is no user-preference signal for a panellist to be
agreeable towards. A run with no rivals still works, but the protection is
weaker, so add rivals when you have them.

## Routing

Reviews run on an EU-hosted, zero-retention endpoint by default. The runner
reads the router's own model metadata and refuses to start unless the model
reports `geolocation: eu`, `data_retention_days: 0` and
`data_used_for_training: false`. What the router actually reported goes into
every verdict header, so a relaxed run is visible in every artefact it
produced.

Three separate guarantees, three separate switches, so that relaxing one does
not silently drop the other two:

    REVIEW_REQUIRE_EU           1
    REVIEW_REQUIRE_NO_TRAINING  1
    REVIEW_REQUIRE_ZDR          1

Unknown counts as failure: a router that does not report a field is refused
rather than read as a quiet yes. `REVIEW_VERIFY=0` skips the check entirely,
and the provenance line then names the router and claims nothing about
jurisdiction, because nothing was checked.

**Pinning the EU base URL is not sufficient on its own.** Requesty's own
documentation is explicit that the EU endpoint guarantees only that their
processing stays in the EU, and that the model must also be an EU model. The
same key works on every regional endpoint, so a typo in the base URL silently
downgrades the routing with no error. This is why the check is per model and at
request time rather than read from config.

**EU-hosted is not EU-made.** Most models on this endpoint are built by
American and Chinese laboratories and run on European infrastructure under
zero retention. Of those offered, only Mistral's are from a European
laboratory. Both facts belong in the record.

## Citation verification

    tools/verify-citations.py evidence/ conjectures/

Resolves identifiers against Crossref, DataCite, PubMed, arXiv and
ClinicalTrials.gov, caches successes permanently and failures for a week, and
fails the build on anything that does not resolve.

Two things it deliberately does not do. It does not use Crossref's
`query.bibliographic` fuzzy search as an existence check, because that endpoint
returns high-scoring hits for entirely invented references and its `score` is
an unbounded Lucene score rather than a confidence. And it does not claim that
a resolved citation *supports* the sentence it is attached to: only 51.5% of
sentences in generative search output are fully supported by their citations
(arXiv:2304.09848), so support is a separate question and gate 03 asks it.

Set `CROSSREF_MAILTO` and, if you have one, `NCBI_API_KEY`. Both registries
give politer service to clients that identify themselves, and the NCBI key
raises the rate limit from 3 to 10 requests per second. The key travels in the
query string, so the tool redacts `api_key=` (and the key's own value) from
everything it prints.

**Lists.** `PMIDs 1, 2, 3`, `PMIDs 1 and 2`, `PMIDs 1, 2 and 3`, `PMID 1, 2` and
`PMID 1; PMID 2` each yield one identifier per number, and a list that ends a
line on a comma or "and" continues on the next line (each ID is reported at its
own line). A number after the first is a list member only if it has 5-8 digits
and what follows it ends or continues the list: end of line, one of `, ; . ) ] |`,
" and " plus another number, or a verb such as "are"/"include"/"against". "PMID
1234567, 20000 patients", "..., 12345-12350" and "..., 2345678 mice" capture only
the first. A 9-digit number after "PMID" is no longer extracted at all (it is not
a PMID). PMCIDs are matched one by one and need no list handling.

Two known limits of the list rule. (a) A 5-8 digit count directly after a PMID is
still read as a list member when it is followed by one of the allowed verbs, by
`, ; . ) ] |` or by the end of the line ("PMID 1234567, 20000 were enrolled",
"PMID 1234567, 20000."), so write counts away from PMID lists. (b) A genuine list
member followed by anything else (an opening parenthesis, a colon, a marker such
as `[UNVERIFIED]`, "doi:", a noun, "n = ...") is not extracted, so give such an
identifier its own "PMID n". To keep (b) from being silent, a 7-8 digit number
that directly follows a list separator and is refused this way (across a wrapped
line too) gets a WARN "possible PMID not checked: write it as its own 'PMID n'".
It never changes the exit code, is not cached and is not looked up; 5-6 digit
refusals stay silent because they are usually counts.

**`[UNVERIFIED]`.** The marker covers the one identifier nearest to it on the
same line (a tie goes to the identifier before it, and anything more than 80
characters away is not covered). It no longer hides a broken neighbour, so each
identifier of an unverified paper or list needs its own marker.

**Retraction warning.** If PubMed lists the record as a "Retracted Publication",
or Crossref's `updated-by` / `relation` names a retraction, the tool prints a
WARN `RETRACTED`. It never fails the build. A line that carries the literal tag
`[RETRACTED]` has acknowledged it and is not warned. Unlike `[UNVERIFIED]`,
this tag is not scoped: it silences every identifier on its line. A retraction
is also appended to an existing warning (for example an `[UNVERIFIED]` one). The flag is read from fresh
responses: an entry cached before this existed has no retraction field, so run
once with `--no-cache` to refresh them.

**Network trouble.** HTTP 403, 429, 5xx, timeouts, malformed bodies and
unexpected response shapes are all "unreachable": they warn, are never cached,
and become failures under `--strict-network`. A `Retry-After` sleep is capped at
30 seconds. The cache is written atomically; if it cannot be written the tool
warns on stderr and carries on.

Offline tests: `python3 -m unittest tools/test_verify_citations.py`.

## Verdict helper

`simulations/verdict.py` raises `ValueError` on non-finite input and on a `ci`
other than 0.95 with df < 30. Its zero-variance guard
(`reject_zero_variance=True`) is **off by default**. That is a known limitation,
kept so that S-003's recorded result (P1, 1.0 in every seed, SUPPORTED) stays
reproducible; the simulations are closed (D-004).

## Evidence lint

    tools/lint-evidence.py

Runs in CI. Three checks, each failing with `file:line`: every
`evidence/NN-*.md` has a row in the index table of `evidence/README.md`; every
table with a "Source status" column carries exactly one of the four backticked
tags in that column (a pipe inside backticks does not split a cell; a row whose
cell count differs from the header is reported rather than guessed at); and
every paragraph starting `**Correction,` carries a real ISO date straight after
the comma. Tests: `python3 -m unittest tools/test_lint_evidence.py`.

## Privacy backstop

    tools/lint-privacy.py

Runs in CI over every tracked file, but CI does not run the institution check
or the personal-name check: both list files are local and absent on the runner,
so those two run only on a machine that has the files. It is a safety net, not the primary
control: the primary control is not writing case material into a public
repository in the first place. It redacts its own output, because a privacy
linter that prints the private data into a CI log has defeated itself.

To have it check for specific names, create `tools/.privacy-names`, one
lowercase token per line. That file is gitignored by design, since a list of
the names that must not appear is itself something you would not publish.

The institution check works the same way: put hospital and insurer names, one
per line (`#` comments allowed), in `tools/.privacy-institutions`. That file is
also gitignored. Without it the institution check is skipped, with a notice.

## Dashboard

    tools/build-dashboard.py

Regenerates `docs/index.html`, a single self-contained page. It opens with a
plain-language notice (not medical advice) and a short introduction, then the
evidence base (per brief: the title as the link, the one-line subject from the
index table of `evidence/README.md`, date, dated correction notes, and either
the rows per Source status tag or the ESTABLISHED / CONTESTED / SPECULATIVE
counts, or "no labels in this brief"), then the decision ledger, then the
"Archive: the original programme" part holding the conjecture status, the
lineage graph, the calibration plot, the hard core board, panel history and
the refuted list. A file `evidence/00-*.md` is a companion page: listed first
under "Start here", not counted as a brief. Standard library only,
inline SVG, no CDN, no build step, so it works offline and from `file://`.
Nothing on it is hand-maintained; it is read from the same files everything
else in this table reads from.

    tools/build-dashboard.py --check

Regenerates into a temp file and exits 1 if it differs from the committed
`docs/index.html`, printing that the dashboard is stale. CI runs this after
the other checks, so a conjecture, ledger or evidence edit that was not
followed by a regeneration fails the build rather than shipping a page that
quietly stopped being true.
