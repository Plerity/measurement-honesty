"""Command line: ``measurement-honesty check FILE`` and ``measurement-honesty expected N RATE``.

Exit status: 0 clean, 1 at least one violation, 2 usage, input or output error
(including a closed output pipe, which ends the run quietly). These statuses
hold whenever at least one of standard output and standard error can be written;
when neither can be, nothing can be reported and the status is whatever the
interpreter gives (it may be 120). The commands read only the file you name and
write only to standard output and standard error.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

from . import __version__
from .floor import _p_zero, expected_count, zero_is_informative
from .gates import check_record

EXIT_OK = 0
EXIT_VIOLATIONS = 1
EXIT_ERROR = 2


class _InputError(Exception):
    """The input cannot be read as records."""


def _load_records(path: str) -> list[Any]:
    try:
        with open(path, encoding="utf-8-sig", newline="") as handle:
            text = handle.read()
    except (OSError, UnicodeDecodeError, MemoryError) as exc:
        raise _InputError(f"cannot read {path!r}: {type(exc).__name__}: {exc}") from exc
    stripped = text.strip()
    if not stripped:
        raise _InputError(f"{path!r} is empty: expected a JSON array or JSON lines")
    hint = "expected one JSON object per line, or a JSON array of objects"
    try:
        if stripped.startswith("["):
            try:
                array = list(json.loads(stripped))
            except json.JSONDecodeError as exc:
                raise _InputError(f"{path!r} is not valid JSON: {exc} ({hint})") from exc
            if not array:
                raise _InputError(f"{path!r} holds no records: expected a JSON array or JSON lines with at least one")
            return array
        records: list[Any] = []
        # JSON Lines separates records by "\n" only; U+2028, U+2029 and U+0085 may
        # appear unescaped inside a string, so str.splitlines() must not be used.
        for number, line in enumerate(text.split("\n"), start=1):
            line = line.rstrip("\r")
            if not line.strip():
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise _InputError(f"{path!r} line {number} is not valid JSON: {exc} ({hint})") from exc
        return records
    except (ValueError, RecursionError, MemoryError) as exc:
        # Not a JSONDecodeError: for example an integer with too many digits,
        # or nesting deeper than the interpreter allows.
        raise _InputError(f"{path!r} cannot be parsed: {type(exc).__name__}: {exc}") from exc


def _run_check(path: str) -> int:
    try:
        records = _load_records(path)
    except _InputError as exc:
        print(f"measurement-honesty: {exc}", file=sys.stderr)
        return EXIT_ERROR
    lines: list[str] = []
    bad_records = 0
    for index, record in enumerate(records, start=1):
        if not isinstance(record, dict):
            print(f"measurement-honesty: record {index} is not a JSON object", file=sys.stderr)
            return EXIT_ERROR
        found = check_record(record)
        if found:
            bad_records += 1
        lines.extend(f"record {index}: {violation}" for violation in found)
    for line in lines:
        print(line)
    print(
        f"{len(records)} record(s) checked, {len(lines)} violation(s) in {bad_records} record(s)",
        file=sys.stderr,
    )
    return EXIT_VIOLATIONS if lines else EXIT_OK


def _quote(text: str) -> str:
    return repr(text if len(text) <= 40 else text[:37] + "...")


def _plain_number(text: str) -> bool:
    """Whether ``text`` avoids the two spellings Python's number parsers accept but nobody types on purpose.

    Those are ``_`` between digits (``1_000``) and digits from other scripts (Arabic-Indic, full-width).
    """
    return text.isascii() and "_" not in text


def _alpha_value(text: str) -> float:
    """``--alpha`` as a float; the same plain spellings as N and RATE."""
    if _plain_number(text):
        try:
            return float(text)
        except ValueError:
            pass
    raise argparse.ArgumentTypeError(f"invalid float value: {_quote(text)}")


def _run_expected(n_text: str, rate_text: str, alpha: float) -> int:
    try:
        if not _plain_number(n_text):
            raise ValueError(f"N must be a non-negative whole number, got {_quote(n_text)}")
        try:
            n = int(n_text)
        except ValueError:
            if n_text.strip().lstrip("+-").isdecimal():
                raise ValueError(
                    f"N has {len(n_text.strip())} characters, more than Python reads as an integer by default"
                ) from None
            raise ValueError(f"N must be a non-negative whole number, got {_quote(n_text)}") from None
        if not _plain_number(rate_text):
            raise ValueError(f"RATE must be a number between 0 and 1, got {_quote(rate_text)}")
        try:
            rate = float(rate_text) + 0.0
        except ValueError:
            raise ValueError(f"RATE must be a number between 0 and 1, got {_quote(rate_text)}") from None
        if rate == 0.0 and any(ch in "123456789" for ch in rate_text.lower().split("e")[0]):
            if rate_text.lstrip().startswith("-"):
                raise ValueError(f"RATE must be between 0 and 1, got {_quote(rate_text)} (it is negative)")
            raise ValueError(
                f"RATE {_quote(rate_text)} is too small for a float (it rounds to 0); write 0 if you mean zero"
            )
        expected = expected_count(n, rate)
        informative = zero_is_informative(n, rate, alpha=alpha)
    except ValueError as exc:
        print(f"measurement-honesty: {exc}", file=sys.stderr)
        return EXIT_ERROR
    print(f"n: {n}")
    print(f"rate: {rate:.10g}")
    print(f"expected: {expected:.10g}")
    print(f"P(zero), (1 - rate) ** n: {_p_zero(n, rate):.4g}")
    # repr, not a fixed number of digits: 0.9999999999999999 must not be echoed as 1.
    if informative:
        print(f"zero is informative at alpha={alpha!r}: yes (a zero would be unusual at this rate)")
    else:
        print(f"zero is informative at alpha={alpha!r}: no (a zero is an ordinary outcome and convicts nothing)")
    return EXIT_OK


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="measurement-honesty",
        description="Check experiment result records, and read a count against a sample floor.",
        allow_abbrev=False,
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser(
        "check",
        help="check every record in FILE (JSON array or JSON lines)",
        description="Prints one line per violation: the record number (1-based), the code and the reason. "
        "Exit 0 when clean, 1 when a record breaks a gate, 2 when the file cannot be read.",
        allow_abbrev=False,
    )
    check.add_argument("file", metavar="FILE")

    expected = sub.add_parser(
        "expected",
        help="print N x RATE and whether a zero would be informative",
        description="Prints the expected count N x RATE, the probability of a zero, (1 - RATE) ** N, and "
        "whether observing zero would be evidence against RATE.",
        allow_abbrev=False,
    )
    expected.add_argument("n", metavar="N", help="number of trials (non-negative integer)")
    expected.add_argument("rate", metavar="RATE", help="benchmark rate between 0 and 1")
    expected.add_argument(
        "--alpha",
        type=_alpha_value,
        default=0.05,
        help="a zero is informative below this probability (default 0.05)",
    )
    return parser


def _dispatch(args: argparse.Namespace) -> int:
    if args.command == "check":
        code = _run_check(args.file)
    else:
        code = _run_expected(args.n, args.rate, args.alpha)
    sys.stdout.flush()  # main() has already stopped if standard output is closed
    return code


def _fail_write(exc: Exception) -> int:
    """Report an output failure in one line (none for a closed pipe) and return the error status."""
    # BrokenPipeError: the reader closed the pipe (for example `| head`), which
    # is not worth a message. Any other write error is reported in one line.
    if not isinstance(exc, BrokenPipeError):
        try:
            print(f"measurement-honesty: cannot write output: {type(exc).__name__}: {exc}", file=sys.stderr)
        except (OSError, ValueError):
            pass  # standard error is unusable too
    # Point both streams at /dev/null so the flush at interpreter exit stays
    # quiet (the recipe in the Python documentation for SIGPIPE) and the exit
    # status stays 2.
    for stream in (sys.stdout, sys.stderr):
        try:
            os.dup2(os.open(os.devnull, os.O_WRONLY), stream.fileno())
        except (OSError, ValueError, AttributeError):
            pass
    return EXIT_ERROR


def _flush_error() -> Exception | None:
    """Flush both standard streams; return the first error, or ``None`` if both flushed."""
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            try:
                stream.flush()
            except (OSError, ValueError) as exc:
                return exc
    return None


def main(argv: list[str] | None = None) -> int:
    """Run the command line and return the exit status.

    The status is 0, 1 or 2 as described in the module docstring whenever at least
    one of standard output and standard error can be written. When neither can be
    written there is nowhere to report anything, and the status is whatever the
    interpreter gives (it may be 120, from its own flush at exit).

    ``--help`` and ``--version`` (printed by ``argparse``) exit with status 0 when
    their text could be written and with status 2 when it could not. With standard
    output closed, ``argparse`` prints them on standard error and they exit 0.

    This function is meant for the console script and changes the process it
    runs in: once the arguments are parsed it switches ``sys.stdout`` and
    ``sys.stderr`` to ``errors="backslashreplace"``, and after an output failure
    it points the process's file descriptors 1 and 2 at /dev/null.
    """
    try:
        args = _build_parser().parse_args(argv)
    except SystemExit:
        # argparse has printed (help, version or a usage error) and wants to exit.
        # If what it printed cannot be flushed, the interpreter would report
        # that at exit with status 120.
        problem = _flush_error()
        if problem is None:
            raise
        return _fail_write(problem)
    except OSError as exc:
        # Older argparse versions let a write error escape while printing a usage error.
        return _fail_write(exc)
    except AttributeError:
        # Python 3.10's argparse writes to a closed (None) standard stream.
        if sys.stdout is None or sys.stderr is None:
            problem = _flush_error()
            return EXIT_ERROR if problem is None else _fail_write(problem)
        raise
    # A value the terminal's encoding cannot show must not turn into a traceback.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="backslashreplace")  # type: ignore[union-attr]
        except (AttributeError, ValueError, OSError):
            pass
    if sys.stdout is None:  # the process was started with standard output closed
        try:
            print("measurement-honesty: cannot write output: standard output is closed", file=sys.stderr)
        except OSError as exc:
            return _fail_write(exc)
        return EXIT_ERROR
    try:
        return _dispatch(args)
    except OSError as exc:
        return _fail_write(exc)


if __name__ == "__main__":
    sys.exit(main())
