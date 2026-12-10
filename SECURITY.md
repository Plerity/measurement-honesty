# Security

## Reporting a problem

Please report a suspected vulnerability privately, through this repository's
"Report a vulnerability" button (GitHub private vulnerability reporting), and
not in a public issue.

Do not paste real data into an issue, a pull request or a report. To show a
problem, use a made-up record of the same shape, as the files in `examples/`
and `tests/` do.

## What this tool does and does not do

`measurement-honesty` reads the record file you give it (and the numbers you
type on the command line), checks the structure of each record and does some
arithmetic. It writes nothing, opens no network connection and starts no other
program. It does not check that the numbers in a record are true, so a record
that passes is not a verified result. The README's "Limits" section says more.

The `check` command reads the whole file into memory and parses it with
Python's `json` module, so a very large file needs that much memory. Do not
point `check` at a device or an endless stream; it reads until the end.

## Supported versions

The latest release.
