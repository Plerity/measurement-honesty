# measurement-honesty

A write-time gate for the result records that people or AI agents log about
experiments, campaigns and offer tests. It refuses a record that claims more
than its fields can support: a "measured" result with no sample size or unit,
any result with no measurement window, a record still waiting for its
measurement that never wrote down what it expected, or a status and confidence
tier that contradict each other. It also does the small piece of arithmetic that
stops a zero from being read as a failure: below a sample floor, compute
`expected = n x benchmark rate` first, and if that is near zero, observing zero
convicts nothing.

Python 3.10+, standard library only, no network.

**What it checks, and what it does not.** It checks the *structure* of a record
and some *arithmetic*. It does not check that any number in a record is true,
that a window is real, or that an expectation was written before the result:
a record that passes is not a verified result. See "Limits" below.

**What it touches.** The library works on the mappings you pass it. The command
line reads only the one file you name (and the numbers you type) and writes only
to standard output and standard error. It writes no file, opens no network
connection and starts no other program.

## Install

Until the package is published on PyPI, install it from GitHub or a checkout:

```bash
pip install git+https://github.com/plerity/measurement-honesty
# or, from a checkout:
pip install .
```

The GitHub workflow in this repository runs the tests on Python 3.10 to 3.14
(see "Limits" for the versions the tests have been run on so far).

## A walk-through

### The command line

`examples/records.jsonl` holds six made-up records, two good and four bad. One
JSON object per line; a JSON array of objects works too.

```console
$ measurement-honesty check examples/records.jsonl
record 3: MH004 missing-sample-size: status 'measured' claims a measured outcome but sample_size is missing. A verdict without an n cannot be weighed against chance variation; give sample_size (the denominator the result is a share of) and sample_unit.
record 3: MH006 missing-sample-unit: sample_unit is required for a measured outcome (for example 'emails_sent', 'page_views', 'sessions'). A count without a unit does not say what was counted.
record 4: MH001 missing-window: measurement_window is required: state the window the result was measured over or, for a record that is not measured yet, why it is not measured yet. A result with no window cannot be compared with another period or checked for overlapping changes.
record 4: MH009 tier-contradicts-status: status 'resolved' claims a measured outcome but confidence_tier 'pending-measurement' is not a measured tier (['internal-measured', 'live-URL', 'vendor-sourced']). Either the record is measured and needs a tier that says where the figure came from, or it is not measured yet and its status is wrong.
record 5: MH003 invalid-tier: confidence_tier 'anecdotal' is not recognised; it must be one of ['internal-measured', 'live-URL', 'pending-measurement', 'vendor-sourced']. The tier says where a figure came from, so it cannot be left out or invented.
record 5: MH008 missing-expected-outcome: status 'running' is awaiting a measurement, so expected_outcome is required: write down the expected value first (for example '400 sends x 2% benchmark rate = 8 expected clicks') so the result is judged against a number chosen before it was seen.
record 6: MH005 invalid-sample-size: sample_size must be a non-negative integer, got True (bool). A bool, a float or a text number is not a count.
6 record(s) checked, 7 violation(s) in 4 record(s)
$ echo $?
1
```

The violation lines go to standard output; the last line (the summary) goes to
standard error. Record numbers start at 1. The exit status is 0 when every
record is clean, 1 when at least one record breaks a gate, and 2 when the file
cannot be read or holds no record at all (an empty file, or `[]`) or an input
value is invalid (including a file the JSON parser
cannot handle, such as an integer of more than 4,300 digits or nesting deeper
than Python allows) or the output cannot be written. Each of those ends with
one `measurement-honesty: ...` line on standard error (none for a closed output
pipe, which ends quietly) and never a traceback. With standard error closed
(`2>&-`), the summary and those messages go to standard output instead; the
exit statuses are unchanged.
**These statuses hold whenever at least one of standard output and standard
error can be written and the interpreter can start (a directory inherited as
standard output or standard error stops the interpreter itself, with status 1,
before this program runs). When neither can be written there is nowhere to
report anything, and the exit status is whatever the interpreter gives (it may
be 120).**

With one stream unusable, the status is 2 only when the work needed that stream;
otherwise it is the documented status for the work done:
a closed output pipe (`check big.jsonl | head -1`, `--help | true`) ends quietly
with status 2 when something is written after the reader has gone, but
`check examples/records.jsonl | head -1` gives 1 (the verdict), because its few
lines fit in the pipe buffer and are written before the pipe closes; a standard
output that is closed at start (`>&-`) gets one line on standard error and
status 2; an unwritable standard error (`2>/dev/full`) gets no message, because
nothing can be printed, and the status is 2 when something had to be written
there (the summary of `check`, an error message) and the normal status when not
(`expected 16 0.01 2>/dev/full` prints only to standard output and gives 0).

Errors in the command line itself, such as a missing argument or a `--alpha`
that is not a number, come from Python's `argparse`: a usage line, then its own
message, with status 2 (also when standard error is unwritable or closed).
`--help` and `--version` are `argparse`'s too: written, they exit 0; when their
output cannot be written they end with status 2: with one line on standard
error for an unwritable device such as `/dev/full`, and with no line at all for a
closed pipe. With standard output closed (`>&-`)
`argparse` prints them on standard error instead and they exit 0 on every Python
version tried (3.10 to 3.14); with both streams closed, nothing is written and
the status is 0 on 3.11 to 3.14 and 2 on 3.10.

A line is a record: JSON Lines files are split on the line feed only (an
unescaped U+2028, U+2029 or U+0085 inside a string is read as part of the
string), and a trailing carriage return is ignored. A blank line (empty, or
holding only white space) is skipped without a word and is not a record, so
the record numbers count records, while a JSON error names the physical line
of the file (`line 5`), blank lines included; the two can differ. Characters
the terminal's encoding cannot show are printed as backslash escapes.

`main()` is the console script's entry point and is meant to be the last thing
a process does. It changes the process it runs in: once the arguments are
parsed it sets `errors="backslashreplace"` on `sys.stdout` and `sys.stderr`, and
after an output failure it points the process's file descriptors 1 and 2 at
`/dev/null` (so the interpreter's own flush at exit stays quiet and the status
stays 2). Call it from your own code only if that is acceptable, or run the
command in a subprocess.

The second command answers "could I have expected to see anything yet?". N,
RATE and `--alpha` are read as plain ASCII numbers: `1_000` and digits from
other scripts are refused, and so is a RATE so small that it rounds to 0
(`1e-400`; write `0` for zero).

```console
$ measurement-honesty expected 16 0.01
n: 16
rate: 0.01
expected: 0.16
P(zero), (1 - rate) ** n: 0.8515
zero is informative at alpha=0.05: no (a zero is an ordinary outcome and convicts nothing)
$ measurement-honesty expected 1000 0.01
n: 1000
rate: 0.01
expected: 10
P(zero), (1 - rate) ** n: 4.317e-05
zero is informative at alpha=0.05: yes (a zero would be unusual at this rate)
```

### The library

```python
from measurement_honesty import (
    MeasurementHonestyError, Policy, check_record, expected_count, floor_verdict,
    parse_citation, validate_record, zero_is_informative,
)

record = {
    "status": "measured",
    "confidence_tier": "internal-measured",
    "measurement_window": "2026-11-01 to 2026-11-30",
    "measured_outcome": "3 replies",
}

for violation in check_record(record):      # every violation, not just the first
    print(violation.code, violation.name)
# MH004 missing-sample-size
# MH006 missing-sample-unit

try:
    validate_record(record)                  # raises on the first, lists the rest
except MeasurementHonestyError as error:
    print([v.code for v in error.violations])
# ['MH004', 'MH006']

print(expected_count(16, 0.01), zero_is_informative(16, 0.01))
# 0.16 False
print(floor_verdict(500, 2, 0.01))
# FloorVerdict(n=500, observed=2, rate=0.01, expected=5.0, min_expected=3.0,
#              inconclusive=False, comparison='below',
#              lower_tail=0.1233857743535664, upper_tail=0.9602452591676175)
print(parse_citation("reply rate about 3% — vendor benchmark report (2026-03-01), vendor-sourced"))
# Citation(claim='reply rate about 3%', source='vendor benchmark report',
#          date=datetime.date(2026, 3, 1), tier='vendor-sourced')
```

(The output above was produced by running this code; the long lines are wrapped
here for reading.)

## The gates

`check_record(record, *, policy=None)` returns a list of `Violation` objects, each
with a stable `code`, a short `name`, the `field` it is about and a `message`
that says what is missing and why it matters. `validate_record` raises
`MeasurementHonestyError` (a subclass of `ValueError`) instead; its `violations`
attribute holds the whole list. A code is never reused for a different check.

| Code | Name | Raised when |
|---|---|---|
| MH001 | missing-window | `measurement_window` is absent or blank. Every record needs one: the window a result was measured over or, for a record not measured yet, why it is not. A figure with no window cannot be compared with another period or checked against changes made during it. |
| MH002 | invalid-status | `status` is absent or not in the policy's statuses. Status-dependent gates are skipped for that record. |
| MH003 | invalid-tier | `confidence_tier` is absent or not in the policy's tiers. The tier-against-status gate is skipped. |
| MH004 | missing-sample-size | A measured status (`measured`, `resolved`) with no `sample_size`. |
| MH005 | invalid-sample-size | A `sample_size` that is present (not `None`), on any status, is not a non-negative `int`. A `bool`, a `float` and a numeric string are all refused; `0` is accepted. |
| MH006 | missing-sample-unit | A measured status with a blank or non-text `sample_unit`. |
| MH007 | missing-measured-outcome | A measured status with a blank or non-text `measured_outcome`. |
| MH008 | missing-expected-outcome | An awaiting status (`running`, `pending_measurement`) with a blank `expected_outcome`. The expectation is written first so the result is judged against a number chosen before it was seen; without it any result can be explained afterwards. |
| MH009 | tier-contradicts-status | A measured status whose tier is not one of the policy's measured tiers (by default, the `pending-measurement` placeholder). |
| MH010 | invalid-category | Only when the policy sets `allowed_categories`: the record has a `category` outside that set. A record with no `category` is not refused. |
| MH011 | disallowed-evidence-metric | Only when the policy sets `disallowed_evidence_metrics`: the record's `evidence_metric` (a string, or a list or tuple of strings) names one of them, compared as described under "Policy". |
| MH012 | invalid-evidence-metric | Only when the policy sets `disallowed_evidence_metrics`: `evidence_metric` is present but is not a string or a list or tuple of strings (a set, a dict, a number, bytes, a nested list, a list with a non-string item), so it cannot be checked. |

Fields read: `status`, `confidence_tier`, `measurement_window`, `sample_size`,
`sample_unit`, `measured_outcome`, `expected_outcome`, and, only under a policy
that asks for them, `category` and `evidence_metric`. Any other key is ignored.

**What counts as text.** A text field counts as present when it is a string with
at least one visible character: one that is not white space, not a control or
format character (Unicode categories `Cc`, `Cf`), not a space, line or paragraph
separator (`Zs`, `Zl`, `Zp`), and not one of the two blank-looking letters
U+2800 (braille blank) and U+3164 (Hangul filler). So a zero-width space, a
soft hyphen, a byte order mark or a no-break space alone is blank. Other
invisible characters (for example the other Hangul fillers) are not recognised.

Violation messages quote an offending value in at most 80 characters.

`check_record` and `validate_record` raise `TypeError` when given something that
is not a mapping. `policy` is keyword-only in both: `check_record(record, Policy())`
is a `TypeError`.

## Policy

`Policy` is a frozen dataclass. `DEFAULT_POLICY` is used when you pass none.

| Field | Default |
|---|---|
| `statuses` | `hypothesis`, `running`, `pending_measurement`, `measured`, `resolved`, `archived` |
| `measured_statuses` | `measured`, `resolved` |
| `awaiting_statuses` | `running`, `pending_measurement` |
| `tiers` | `internal-measured`, `vendor-sourced`, `live-URL`, `pending-measurement` |
| `measured_tiers` | `internal-measured`, `vendor-sourced`, `live-URL` |
| `allowed_categories` | `None` (not checked) |
| `disallowed_evidence_metrics` | empty (not checked) |

Metric names are compared after Unicode NFKC normalisation and case-folding,
with every run of white space, underscores and hyphen-minus characters (U+002D
only; other dashes are not folded) read as one underscore (`normalize_metric`). So `Open Rate`, `open-rate`, `OPEN_RATE` and a full-width
`open_rate` all match `open_rate`. Nothing else is folded: `openrate`,
`open.rate`, `opens` and `open_rate` followed by an invisible character are
different names.

The three tiers say where a figure came from: your own measurement, a vendor's
or other outside party's published figure, or a fact read from a named URL on a
known date. `pending-measurement` marks a record that holds no figure yet.
`Policy(...)` raises `ValueError` if its sets contradict each other (a measured
status that is not a status, a status that is both measured and awaiting, and so
on) or if a name in `disallowed_evidence_metrics` is empty once normalised (for
example `"___"`), and `TypeError` if one of its collections is a bare string or
holds something that is not a string.

Example: a team that does not accept email open rate as evidence. Apple
describes its Mail Privacy Protection, introduced with iOS 15 in 2021, as
stopping "senders from using invisible pixels to collect information about the
user" and as helping "users prevent senders from knowing when they open an
email" ([Apple Newsroom, June 2021](https://www.apple.com/newsroom/2021/06/apple-advances-its-privacy-leadership-with-ios-15-ipados-15-macos-monterey-and-watchos-8/)).
A team that concludes from this that open counts cannot support a verdict can
say so in its policy:

```python
policy = Policy(disallowed_evidence_metrics=frozenset({"open_rate"}))
check_record({**record, "sample_size": 412, "sample_unit": "emails_sent",
              "evidence_metric": "open_rate"}, policy=policy)
# [Violation(code='MH011', name='disallowed-evidence-metric', ...)]
```

Whether open rate should be excluded is the team's decision; the package only
enforces the list you give it.

## The sample floor

```text
expected_count(n, rate)                      # n * rate
zero_is_informative(n, rate, *, alpha=0.05)  # (1 - rate) ** n < alpha
floor_verdict(n, observed, rate, *, min_expected=3.0)
```

(`alpha` and `min_expected` are keyword-only, as is `policy` in `parse_citation`.)

The model: `n` independent trials, each succeeding with probability `rate` (a
benchmark conversion rate you chose). The number of successes `X` is then
binomial. The expected count is `n * rate`, and all probabilities here are exact
binomial probabilities, for any rate from 0 to 1. The chance of seeing none is
`P(0) = (1 - rate)^n`. A zero is evidence against the benchmark only when `P(0)`
is below `alpha`; otherwise it is the ordinary outcome. (With `rate = 1` and
`n >= 1` a zero is impossible, so it is informative.) The comparison is strict
and made in floating point, so when `P(0)` equals `alpha` to within one unit in
the last place the answer can go either way.

`floor_verdict` returns a frozen `FloorVerdict`:

* `inconclusive=True` when `n * rate < min_expected`. Nothing else is filled in.
  A product within 1e-12 (relative) of `min_expected` counts as reaching it, so
  floating-point rounding does not turn away `625 * 0.0048`.
* Otherwise `comparison` (`"below"`, `"equal"` or `"above"`: observed against
  expected, where a difference within a relative 1e-12 counts as equal, so
  `floor_verdict(100, 7, 0.07)` is `"equal"` although `100 * 0.07` is
  `7.000000000000001`) and both tails, `lower_tail = P(X <= observed)` and
  `upper_tail = P(X >= observed)`.

The default `min_expected` is 3.0. It is not taken from any rule of thumb about
views or sends: it comes from an argument about zeros. `(1 - rate)^n` is never
larger than `exp(-n * rate)`, so with `n * rate >= 3` the chance of a zero is at
most `exp(-3) = 0.0498`, below 5%, for any `n` and any rate. (`exp(-e) < 0.05`
first holds at `e = -ln(0.05) = 2.996`.) With fewer than about 3 expected
successes a zero can be more likely than 1 time in 20 and a small count says
little. Pass your own `min_expected` if you want a stricter or looser floor.

An example of using it to choose a floor: a team that wants at least 100 sends
per variant before judging a subject line can check what that buys. At a
benchmark click rate of 2%, 100 sends expect 2 clicks and `P(0)` is
`0.98 ** 100 = 13.3%`, so a zero from either variant is still an ordinary outcome:

```console
$ measurement-honesty expected 100 0.02
n: 100
rate: 0.02
expected: 2
P(zero), (1 - rate) ** n: 0.1326
zero is informative at alpha=0.05: no (a zero is an ordinary outcome and convicts nothing)
```

(The 100 and 2% are illustrations, not defaults of this package.)

**This is a screening heuristic, not a significance test.** It asks whether a
count could have told you anything yet. It does not compare two variants, does
not correct for looking at the data more than once, assumes the benchmark rate is
known and the trials independent, and says nothing about power. For an A/B
comparison use a statistics package.

Inputs are validated, and every rejection is a `ValueError` (never an
`OverflowError`): `n` and `observed` must be non-negative integers (not `bool`),
`observed` cannot exceed `n`, `rate` must be between 0 and 1, and `min_expected`
must be a finite number of at least 0. `floor_verdict` accepts `n` up to
`MAX_TRIALS = 10**12` and refuses more, because the tail sums take a number of
steps proportional to the standard deviation of the count (at most
`sqrt(n) / 2`); at the limit one call took under a second on the machine it was
tried on. `expected_count` and `zero_is_informative` take any `n` up to about
1.8e308 and refuse a larger `n` with a `ValueError`, because `n * rate` cannot
be formed.

**Accuracy of the tails.** The tails are computed from log-gamma values, whose
rounding error grows with `n`. The relative error of the probability of the
central value (the starting point of the sums), worst of two rates (p = 0.5 and
p = 0.25), was: 8.8e-13 at n = 1,000; 1.5e-11 at 10,000; 1.1e-10 at 100,000;
1.9e-9 at 1,000,000; 1.3e-8 at 10,000,000 (measured here against exact integer
arithmetic, and again by an independent reader against a 60-digit reference);
and, measured only by that reader against the 60-digit reference, 2.4e-7 at
10**8, 2.2e-6 at 10**9, 1.2e-5 at 10**10, 5.1e-4 at 10**11 and 2.2e-3 at 10**12.
Away from the centre at the limit it is worse: that reader measured up to
5.3e-3 for the probability of a few successes in 10**12 trials at a rate of
3e-12, and of 4.2e-3 and 3.1e-3 for the lower and upper tail of 3 successes
there. The cause is that `lgamma(n + 1)` is about 2.6e13 at the limit, where
neighbouring floating-point numbers are 0.004 apart. Over random shapes (6,000
per `n`) the same reader's worst relative error of the probability of a single
value was 7.3e-6 at 10**9, 4.8e-5 at 10**10, 6.9e-4 at 10**11 and 7.4e-3 at
10**12, and the tails inherit that error. So treat the tails as accurate to about
1% at 10**12, about 1e-3 at 10**11, and 1e-4 or better below 10**10. The tests compare the tails with exact rational arithmetic for `n` up
to 2,000 and with exact integers for the central value at `n` = 100,000. A tail
smaller than about 1e-308 has lost precision, and one smaller than about 5e-324
is reported as `0.0` (floating-point underflow).

## Citations

```text
parse_citation("<claim> — <source> (<YYYY-MM-DD>), <tier>")   # Citation or None
```

The separator after the claim is an em dash or two hyphens (`--`), with one or
more plain spaces on both sides (a tab, a no-break space or a line break does not
count); the claim ends at the first separator. The source runs to the last
`(date)`, which needs a space before it and a comma after it. The date must be a
real calendar date and the tier must be in the policy's tiers (all of them, so
`pending-measurement` parses); a tier cannot contain white space or a comma. A
line of more than `MAX_CITATION_LENGTH` (4,096) characters returns `None` without
being read, which also bounds the time a hostile line can take. Anything else
that does not match returns `None`. This is a parser for
one line you hand it. It does not scan text for numbers that lack a citation,
does not look the source up, and does not judge whether a date is plausible: a
date in the future parses.

## Limits

* **Structure, not truth.** A record can pass every gate and still be wrong or
  invented. Nothing checks that `sample_size` matches the data, that
  `measured_outcome` is consistent with it (14 successes out of 12 asks passes),
  or that the tier is the right one.
* **Text is only checked for being visible.** `"n/a"` is a valid window,
  unit or outcome. The window is free text: it is not parsed, ordered or
  compared with anything. Some invisible characters are not recognised (see
  "What counts as text").
* **Nothing proves the expectation came first.** `expected_outcome` is required
  before the result is recorded, but the package cannot tell when it was written.
  If that order matters to you, keep the records in a place with its own history
  (version control, an append-only log, a registry).
* **Misspelled field names are not noticed.** Unknown keys are ignored. A
  misspelled required field is reported as missing, but a misspelled optional
  one (`catagory`, `evidence_metrics`) is silently skipped, so the check you
  configured does not run for that record.
* **Metric matching is by name.** Only the folding described under "Policy" is
  applied; `open rate` and `opens` are different names, and a metric named in a
  free-text field is not looked for.
* **No semantic gates.** It does not detect tiers being blended in one verdict,
  uncited figures in prose, or a verdict drawn from a count below your floor.
  `floor_verdict` is a function you call; no record gate calls it.
* **The floor maths is a heuristic** (see above): exact binomial tails for
  independent trials at a known rate, nothing more. Their accuracy for large `n`
  is given under "The sample floor"; `n` above 10**12 is refused.
* **One policy per run on the command line.** `check` uses the default policy; to
  use another, call the library.
* **The command line reads the whole file into memory.** An independent reader
  measured a peak of about 8.5 times the file size for ordinary records (a 61 MB
  file of 400,000 records peaked at 521 MB). It is more for very small records
  with many violations, because every violation line is held until the end: up
  to about 15 times for 90-byte records with three violations each, and about
  350 times for 300,000 records of `{}` (a 0.9 MB file).
* **Python versions.** The test suite of 0.1.0 passed on Python 3.10.19,
  3.11.14, 3.12.3, 3.13.11 and 3.14.4 (run on all five, with the package
  imported from `src/`); independent readers ran it from an unpacked source
  distribution too. Windows, macOS and PyPy have not been tried. The GitHub
  workflow lists 3.10 to 3.14; the figures above come from the runs described
  here, not from it.

## Related work

This list was checked on 2026-12-09 by reading each project's own pages. It is
not a survey, and each project's documentation is the authority on what it does.
Star counts were not read.

* **Pre-registration.** The Center for Open Science describes preregistering as
  "specifying your research plan in advance of your study and submitting it to a
  registry" ([cos.io/initiatives/prereg](https://www.cos.io/initiatives/prereg)).
  AsPredicted describes itself as "a platform that makes pre-registrations easy
  to make and evaluate", with time-stamped PDFs ([aspredicted.org](https://aspredicted.org/)).
  Both register a plan with an outside party, which is what supplies the "written
  before the result" guarantee. This package registers nothing and timestamps
  nothing; it only refuses a record that is waiting on a result and has no
  expectation field, which makes a pre-registration habit hard to skip.
* **Sample-size and power calculation.** statsmodels'
  [`NormalIndPower`](https://www.statsmodels.org/stable/generated/statsmodels.stats.power.NormalIndPower.html)
  computes power and solves for sample size for a two-sample z-test. That answers
  "how many observations do I need to detect this difference". The floor
  functions here answer a narrower question, "given this many trials and this
  benchmark rate, could a zero or a small count have told me anything?", and
  compare nothing between variants.
* **Experimentation platforms.** [GrowthBook](https://github.com/growthbook/growthbook)
  describes itself as "Open Source Feature Flags, Experimentation, and Product
  Analytics", and its [statistics documentation](https://docs.growthbook.io/statistics/overview)
  describes Bayesian and frequentist engines. It analyses experiment data. This
  package analyses nothing; it validates the shape of a record somebody writes
  about an experiment, whatever tool produced the numbers.
* **A/B analysis libraries.** For example, the README of
  [leab](https://pypi.org/project/leab/) (version 0.1.11, BSD-3-Clause) describes
  it as "a Python library for AB testing analysis". The searches run on
  2026-12-09 for this list found libraries for computing sample sizes and
  analysing tests, and none that refuses a result record at write time. That is
  one round of searching, not proof that none exists.

## How this was written

This code was written with AI coding assistants under a person's direction.
Before each release, separate AI review passes read every file, and a person
approves the release.

## Issues and pull requests

Bug reports are welcome, with a made-up record that shows the problem and never
real data (see
[`SECURITY.md`](https://github.com/plerity/measurement-honesty/blob/main/SECURITY.md)).
This is maintained by one person;
there is no promise of support or of a reply time.

## Development

```bash
pip install -e '.[test]'
python -m pytest tests/
```

Building from the source distribution needs setuptools 77 or newer (the licence
fields use the form PEP 639 defines); `pip` and `python -m build` fetch it for
an isolated build, but a build against an older system setuptools fails.

No mock library is used. No test asserts a speed in seconds: the timing tests
compare with a calibration measured in the same run, or one timing with another
(a few subprocess tests pass a 60-second timeout, only so that a hung child
fails the test instead of stalling it). Tests that redirect to `/dev/full` are skipped on a system without that device.
The command-line tests call `main()` directly and also
run `python -m measurement_honesty` as a subprocess; one test imports the package
in a fresh interpreter and checks that no module outside the standard library
was loaded.

## License

Apache License 2.0; see
[`LICENSE`](https://github.com/plerity/measurement-honesty/blob/main/LICENSE) and
[`NOTICE`](https://github.com/plerity/measurement-honesty/blob/main/NOTICE).
"Plerity" is a name of Plerity, Inc.; the license does not grant use of it, and
no trademark license is granted.
