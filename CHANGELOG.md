# Changelog

## 0.2.0

A few inputs that 0.1.0 accepted are now refused; see "Behaviour changes"
below. Apart from that this release is tests and wording: the twelve checks and
the floor arithmetic are unchanged.

### Behaviour changes

* `measurement-honesty check` of a file that holds an empty JSON array (`[]`)
  now exits 2 with a message, as an empty file already did. Before, it exited 0
  and reported "0 record(s) checked".
* `measurement-honesty expected` no longer accepts spellings that only Python's
  number parsers allow: underscores (`1_000`) and digits from other scripts
  (Arabic-Indic, full-width). This applies to N, RATE and `--alpha`. A RATE so
  small that it rounds to 0 (`1e-400`) is refused instead of being read as 0;
  write `0` if you mean zero. A negative RATE that rounds to -0 (`-1e-400`) is
  reported as negative.
* `Policy(disallowed_evidence_metrics=...)` raises `ValueError` for a name that
  is empty once normalised (for example `"___"`). Before, such a name was
  accepted and then matched an `evidence_metric` of `"-"`.

### Fixes

* `expected --alpha` is echoed with the digits it was given: `0.9999999999999999`
  used to print as `alpha=1`.

### Tests

* A test for each violation code that checks which field it names (it was
  checked for five of the twelve).
* Tail probabilities are checked against exact arithmetic and high-precision
  reference values far out in both tails, including at large `n`, and the
  summing loops are checked to stop at once when the first term underflows.
* New tests for the width at which a quoted command-line value is shortened,
  for abbreviated option names being refused, for `Violation` being frozen, for
  `Policy` accepting sets that are equal, and for the 1e-12 tolerance in
  `floor_verdict`.
* The suite now passes under `python -W error`: the subprocess tests close
  their pipes. The subprocess tests also clear the colour settings
  (`FORCE_COLOR`, `PYTHON_COLORS` and similar), which Python 3.14's `argparse`
  uses to colour its usage text.
* Two tests no longer assume the terminal is at least 27 columns wide, and
  three no longer assume Python's default limit on the number of digits in an
  integer.

### Documentation and packaging

* README: the signatures show that `policy`, `alpha` and `min_expected` are
  keyword-only; blank lines in JSON Lines and how records are numbered are
  described; the memory figure says it grows for very small records with many
  violations; what `main()` does to the process after an output failure is
  described; the statement about tests and seconds is corrected; building from
  the source distribution is noted as needing setuptools 77 or newer.
* `Policy` documents the `TypeError` it raises.
* The README says that the exit statuses assume the interpreter can start: a
  directory inherited as standard output or standard error stops the interpreter
  itself, with status 1, before this program runs.
* In the README the signature list and the citation placeholder are shown as
  plain text, not as Python.
* The package metadata and the GitHub workflow cover Python 3.10 to 3.14.
  `.hypothesis/` is gone from `.gitignore`.
* This changelog is included in the source distribution.

## 0.1.0

First public release.
