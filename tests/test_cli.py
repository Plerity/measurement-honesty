"""Tests for the command line (cli.py) and the example file."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

import measurement_honesty
from measurement_honesty.cli import main

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "records.jsonl"

GOOD = {
    "status": "measured",
    "confidence_tier": "internal-measured",
    "measurement_window": "2026-10",
    "sample_size": 10,
    "sample_unit": "sends",
    "measured_outcome": "1 reply",
}
BAD = {"status": "measured", "confidence_tier": "internal-measured", "measurement_window": "2026-10"}


def run(capsys, *argv):
    code = main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


# -- check ---------------------------------------------------------------------


def test_clean_jsonl_exits_zero_and_prints_nothing(tmp_path, capsys):
    path = tmp_path / "r.jsonl"
    path.write_text(json.dumps(GOOD) + "\n\n" + json.dumps(GOOD) + "\n", encoding="utf-8")
    code, out, err = run(capsys, "check", str(path))
    assert (code, out) == (0, "")
    assert "2 record(s) checked, 0 violation(s)" in err


def test_clean_json_array_exits_zero(tmp_path, capsys):
    path = tmp_path / "r.json"
    path.write_text(json.dumps([GOOD, GOOD]), encoding="utf-8")
    assert run(capsys, "check", str(path))[0] == 0


def test_pretty_printed_json_array_is_read(tmp_path, capsys):
    path = tmp_path / "r.json"
    path.write_text(json.dumps([BAD], indent=2), encoding="utf-8")
    code, out, _ = run(capsys, "check", str(path))
    assert code == 1
    assert out.splitlines()[0].startswith("record 1: MH004 missing-sample-size")


def test_violations_exit_one_one_line_each_with_index_and_code(tmp_path, capsys):
    path = tmp_path / "r.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in (GOOD, BAD, GOOD)) + "\n", encoding="utf-8")
    code, out, err = run(capsys, "check", str(path))
    assert code == 1
    lines = out.splitlines()
    assert len(lines) == 3
    assert [line.split(":")[0] for line in lines] == ["record 2"] * 3
    assert [line.split()[2] for line in lines] == ["MH004", "MH006", "MH007"]
    assert "3 record(s) checked, 3 violation(s) in 1 record(s)" in err


def test_bom_is_tolerated(tmp_path, capsys):
    path = tmp_path / "r.jsonl"
    path.write_bytes(b"\xef\xbb\xbf" + json.dumps(GOOD).encode() + b"\n")
    assert run(capsys, "check", str(path))[0] == 0


@pytest.mark.parametrize(
    "content",
    ["", "   \n", "{not json}\n", "[1, 2", '{"a": 1}\n{oops\n', "[1, 2]", '"just a string"\n', "[[]]", "42\n"],
)
def test_unreadable_or_non_object_input_exits_two(tmp_path, capsys, content):
    path = tmp_path / "bad.jsonl"
    path.write_text(content, encoding="utf-8")
    code, out, err = run(capsys, "check", str(path))
    assert code == 2
    assert out == ""
    assert err.startswith("measurement-honesty: ")


def test_missing_file_exits_two(tmp_path, capsys):
    code, _, err = run(capsys, "check", str(tmp_path / "nope.jsonl"))
    assert code == 2 and "cannot read" in err


def test_directory_and_non_utf8_exit_two(tmp_path, capsys):
    assert run(capsys, "check", str(tmp_path))[0] == 2
    path = tmp_path / "latin.jsonl"
    path.write_bytes(b'{"title": "caf\xe9"}\n')
    assert run(capsys, "check", str(path))[0] == 2


def test_bad_json_line_number_is_reported(tmp_path, capsys):
    path = tmp_path / "r.jsonl"
    path.write_text(json.dumps(GOOD) + "\n{oops\n", encoding="utf-8")
    assert "line 2" in run(capsys, "check", str(path))[2]


def test_check_does_not_write_anything(tmp_path, capsys):
    path = tmp_path / "r.jsonl"
    path.write_text(json.dumps(BAD) + "\n", encoding="utf-8")
    before = sorted(p.name for p in tmp_path.iterdir())
    run(capsys, "check", str(path))
    assert sorted(p.name for p in tmp_path.iterdir()) == before
    assert path.read_text(encoding="utf-8") == json.dumps(BAD) + "\n"


# -- the example file ------------------------------------------------------------


def test_example_file_output(capsys):
    code, out, err = run(capsys, "check", str(EXAMPLE))
    assert code == 1
    by_record: dict[str, list[str]] = {}
    for line in out.splitlines():
        head, code_ = line.split(": ", 1)[0], line.split()[2]
        by_record.setdefault(head, []).append(code_)
    assert by_record == {
        "record 3": ["MH004", "MH006"],
        "record 4": ["MH001", "MH009"],
        "record 5": ["MH003", "MH008"],
        "record 6": ["MH005"],
    }
    assert "6 record(s) checked, 7 violation(s) in 4 record(s)" in err


def test_readme_shows_the_real_output_for_the_example_file(capsys):
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    code, out, err = run(capsys, "check", str(EXAMPLE))
    assert code == 1
    assert len(out.splitlines()) == 7
    for line in [*out.splitlines(), err.strip()]:
        assert line in readme
    for args in (("16", "0.01"), ("1000", "0.01"), ("100", "0.02")):
        _, expected_out, _ = run(capsys, "expected", *args)
        for line in expected_out.splitlines():
            assert line in readme


def test_example_good_records_are_clean():
    records = [json.loads(line) for line in EXAMPLE.read_text(encoding="utf-8").splitlines()]
    assert len(records) == 6
    for record in records:
        found = measurement_honesty.check_record(record)
        assert bool(found) == record["id"].startswith("bad-"), record["id"]


# -- expected --------------------------------------------------------------------


def test_expected_small_prints_not_informative(capsys):
    code, out, _ = run(capsys, "expected", "16", "0.01")
    assert code == 0
    assert "expected: 0.16" in out
    assert "P(zero), (1 - rate) ** n: 0.8515" in out
    assert "informative at alpha=0.05: no" in out


def test_expected_large_prints_informative(capsys):
    code, out, _ = run(capsys, "expected", "1000", "0.01")
    assert code == 0
    assert "expected: 10" in out
    assert "informative at alpha=0.05: yes" in out


def test_expected_alpha_option(capsys):
    assert "alpha=0.5: yes" in run(capsys, "expected", "100", "0.01", "--alpha", "0.5")[1]


def test_expected_prints_full_precision_and_no_negative_zero(capsys):
    out = run(capsys, "expected", "61728394506", "0.123456789")[1]
    assert "rate: 0.123456789" in out
    assert "e+" not in out
    out = run(capsys, "expected", "10", "-0")[1]
    assert "rate: 0\n" in out and "expected: 0\n" in out


def test_expected_with_rate_one_says_a_zero_is_impossible_and_informative(capsys):
    out = run(capsys, "expected", "10", "1")[1]
    assert "P(zero), (1 - rate) ** n: 0\n" in out
    assert "informative at alpha=0.05: yes" in out


def test_expected_accepts_an_n_beyond_float_range_or_reports_it(capsys):
    code, out, err = run(capsys, "expected", "1" + "0" * 400, "0.5")
    assert code == 2 and out == "" and "too large" in err
    assert err.count("\n") == 1


def test_expected_names_the_argument_that_is_wrong(capsys):
    assert "N must be" in run(capsys, "expected", "1e3", "0.1")[2]
    assert "RATE must be" in run(capsys, "expected", "10", "50%")[2]
    code, _, err = run(capsys, "expected", "9" * 5001, "0.1")
    assert code == 2 and err.count("\n") == 1 and "N has 5001 characters" in err


def test_long_bad_arguments_are_shortened_in_the_message(capsys):
    err = run(capsys, "expected", "x" * 500, "0.1")[2]
    assert len(err) < 200 and "..." in err


def test_argument_abbreviations_are_not_accepted(capsys):
    with pytest.raises(SystemExit) as info:
        main(["expected", "10", "0.1", "--alph", "0.1"])
    assert info.value.code == 2
    capsys.readouterr()


@pytest.mark.parametrize(
    "args",
    [
        ("-5", "0.1"),
        ("abc", "0.1"),
        ("10", "abc"),
        ("10", "1.5"),
        ("10", "-0.5"),
        ("10", "nan"),
        ("1.5", "0.1"),
        ("10", "0.1", "--alpha", "0"),
        ("10", "0.1", "--alpha", "2"),
    ],
)
def test_expected_bad_input_exits_two(capsys, args):
    code, out, err = run(capsys, "expected", *args)
    assert code == 2
    assert out == ""
    assert err.startswith("measurement-honesty: ")


# -- usage -----------------------------------------------------------------------


@pytest.mark.parametrize("argv", [[], ["nonsense"], ["check"], ["expected", "5"], ["check", "a", "b"], ["--alpha"]])
def test_usage_errors_exit_two(capsys, argv):
    with pytest.raises(SystemExit) as info:
        main(argv)
    assert info.value.code == 2
    capsys.readouterr()


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as info:
        main(["--version"])
    assert info.value.code == 0
    assert capsys.readouterr().out.strip() == f"measurement-honesty {measurement_honesty.__version__}"


def test_help_exits_zero(capsys):
    with pytest.raises(SystemExit) as info:
        main(["check", "--help"])
    assert info.value.code == 0
    assert "record number" in " ".join(capsys.readouterr().out.split())


# -- as a subprocess ---------------------------------------------------------------


def _env() -> dict[str, str]:
    package_parent = str(Path(measurement_honesty.__file__).resolve().parents[1])
    env = dict(os.environ)
    env["PYTHONPATH"] = package_parent
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _jsonl_bytes(*records: dict) -> bytes:
    return b"".join(json.dumps(r, ensure_ascii=False).encode("utf-8") + b"\n" for r in records)


@pytest.mark.parametrize("separator", [0x2028, 0x2029, 0x85, 0x0B, 0x0C, 0x1C, 0x1D, 0x1E])
def test_jsonl_lines_are_split_on_newline_only(tmp_path, capsys, separator):
    path = tmp_path / "r.jsonl"
    record = dict(GOOD, title="before" + chr(separator) + "after")
    bad = dict(BAD, title="x" + chr(separator) + "y")
    path.write_bytes(_jsonl_bytes(record, bad, record))
    code, out, err = run(capsys, "check", str(path))
    assert code == 1
    assert [line.split(":")[0] for line in out.splitlines()] == ["record 2"] * 3
    assert "3 record(s) checked" in err


def test_the_same_record_is_read_from_an_array_file(tmp_path, capsys):
    path = tmp_path / "r.json"
    path.write_text(json.dumps([dict(GOOD, title="a" + chr(0x2028) + "b")], ensure_ascii=False), encoding="utf-8")
    assert run(capsys, "check", str(path))[0] == 0


def test_crlf_line_endings_are_read(tmp_path, capsys):
    path = tmp_path / "r.jsonl"
    path.write_bytes(b"\r\n".join(json.dumps(r).encode() for r in (GOOD, BAD)) + b"\r\n")
    code, out, _ = run(capsys, "check", str(path))
    assert code == 1
    assert [line.split(":")[0] for line in out.splitlines()] == ["record 2"] * 3


def test_a_json_error_hint_says_what_shape_is_expected(tmp_path, capsys):
    path = tmp_path / "obj.json"
    path.write_text(json.dumps(GOOD, indent=2), encoding="utf-8")
    err = run(capsys, "check", str(path))[2]
    assert "one JSON object per line, or a JSON array of objects" in err


def test_an_integer_with_too_many_digits_exits_two_with_one_line(tmp_path, capsys):
    for content in ('{"sample_size": ' + "9" * 5000 + "}\n", '[{"sample_size": ' + "9" * 5000 + "}]"):
        path = tmp_path / "big.json"
        path.write_text(content, encoding="utf-8")
        code, out, err = run(capsys, "check", str(path))
        assert code == 2 and out == ""
        assert err.startswith("measurement-honesty: ") and err.count("\n") == 1


@pytest.mark.parametrize("opener", ["[", '{"a": '])
def test_deeply_nested_input_exits_two_with_one_line(tmp_path, capsys, opener):
    depth = 100_000
    jsonl = tmp_path / "deep.jsonl"
    jsonl.write_text(opener * depth + "\n", encoding="utf-8")
    array = tmp_path / "deep.json"
    array.write_text("[" + opener * depth, encoding="utf-8")
    for path in (jsonl, array):
        code, out, err = run(capsys, "check", str(path))
        assert code == 2 and out == ""
        assert err.startswith("measurement-honesty: ") and err.count("\n") == 1


def test_a_deeply_nested_value_inside_a_record_does_not_crash(tmp_path, capsys):
    depth = 300
    path = tmp_path / "nested.jsonl"
    path.write_text('{"status": ' + "[" * depth + "]" * depth + "}\n", encoding="utf-8")
    code, out, err = run(capsys, "check", str(path))
    assert code == 1 and "MH002" in out and "Traceback" not in err


def test_a_value_the_output_encoding_cannot_show_does_not_crash(tmp_path):
    path = tmp_path / "r.jsonl"
    path.write_bytes(_jsonl_bytes(dict(GOOD, status="café " + chr(0x4E2D)), BAD))
    env = _env()
    env["PYTHONIOENCODING"] = "ascii"
    result = subprocess.run(
        [sys.executable, "-m", "measurement_honesty", "check", str(path)],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert "MH002" in result.stdout
    assert "\\xe9" in result.stdout and "\\u4e2d" in result.stdout


def test_a_closed_output_pipe_ends_quietly_with_status_two(tmp_path):
    path = tmp_path / "big.jsonl"
    path.write_bytes(_jsonl_bytes(*([BAD] * 20_000)))
    proc = subprocess.Popen(
        [sys.executable, "-m", "measurement_honesty", "check", str(path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=_env(),
    )
    assert proc.stdout is not None and proc.stderr is not None
    first = proc.stdout.readline()
    proc.stdout.close()
    stderr = proc.stderr.read()
    assert proc.wait(timeout=60) == 2
    assert first.startswith(b"record 1: MH004")
    assert stderr == b""


@pytest.mark.skipif(not Path("/dev/full").exists(), reason="needs /dev/full")
def test_a_write_error_ends_with_status_two_and_one_line(tmp_path):
    with open("/dev/full", "wb") as sink:
        result = subprocess.run(
            [sys.executable, "-m", "measurement_honesty", "expected", "16", "0.01"],
            stdout=sink,
            stderr=subprocess.PIPE,
            env=_env(),
            check=False,
        )
    assert result.returncode == 2
    lines = result.stderr.decode().splitlines()
    assert len(lines) == 1 and lines[0].startswith("measurement-honesty: cannot write output")


posix_only = pytest.mark.skipif(os.name != "posix" or not Path("/bin/sh").exists(), reason="needs a POSIX shell")
# Tests that redirect to /dev/full also need that device, which not every POSIX system has (macOS does not).
needs_dev_full = pytest.mark.skipif(
    os.name != "posix" or not Path("/bin/sh").exists() or not Path("/dev/full").exists(),
    reason="needs a POSIX shell and /dev/full",
)


def _sh(script: str, *args: str) -> subprocess.CompletedProcess:
    """Run ``script`` in a POSIX shell, with ``$PYTHON -m measurement_honesty`` available as ``mh``."""
    env = _env()
    env["PYTHON"] = sys.executable
    full = 'mh() { "$PYTHON" -m measurement_honesty "$@"; }; ' + script
    return subprocess.run(["/bin/sh", "-c", full, "sh", *args], capture_output=True, text=True, env=env, check=False)


@posix_only
@pytest.mark.parametrize("command", ['mh expected 16 0.01 >&-', 'mh check "$1" >&-', 'mh expected x 0.01 >&-'])
def test_closed_standard_output_ends_with_status_two_and_one_line(command):
    result = _sh(command + "; echo rc=$? >&2", str(EXAMPLE))
    lines = result.stderr.splitlines()
    assert lines[-1] == "rc=2"
    assert "Traceback" not in result.stderr
    assert lines[0].startswith("measurement-honesty: ")
    assert len(lines) == 2


@needs_dev_full
@pytest.mark.parametrize("command", ['mh check "$1"', 'mh expected x 0.01', 'mh check /nonexistent'])
def test_unwritable_standard_error_ends_with_status_two_and_no_traceback(command):
    result = _sh(f'{command} 2>/dev/full >/dev/null; echo rc=$?', str(EXAMPLE))
    assert result.stdout.strip() == "rc=2"
    assert result.stderr == ""


@needs_dev_full
def test_both_standard_streams_unwritable_ends_with_status_two():
    # Neither stream can be written, so the README promises nothing here. This pins what this
    # implementation does on the interpreters it was tried on (it redirects both streams).
    result = _sh('mh check "$1" >/dev/full 2>/dev/full; echo rc=$?', str(EXAMPLE))
    assert result.stdout.strip() == "rc=2"
    assert result.stderr == ""


@needs_dev_full
@pytest.mark.parametrize("flag", ["--version", "--help"])
def test_help_and_version_to_a_full_device_end_with_status_two_and_one_line(flag):
    result = _sh(f"mh {flag} >/dev/full; echo rc=$? >&2")
    lines = result.stderr.splitlines()
    assert lines[-1] == "rc=2"
    assert len(lines) == 2 and lines[0].startswith("measurement-honesty: cannot write output")
    assert "Exception ignored" not in result.stderr and "Traceback" not in result.stderr


@pytest.mark.parametrize("flag", ["--version", "--help"])
def test_help_and_version_to_a_closed_pipe_end_quietly_with_status_two(flag):
    read_end, write_end = os.pipe()
    os.close(read_end)  # the reader is gone before the process starts, so any write fails
    try:
        proc = subprocess.Popen(
            [sys.executable, "-m", "measurement_honesty", flag],
            stdout=write_end,
            stderr=subprocess.PIPE,
            env=_env(),
        )
    finally:
        os.close(write_end)
    assert proc.stderr is not None
    stderr = proc.stderr.read()
    assert proc.wait(timeout=60) == 2
    assert stderr == b""


@posix_only
@pytest.mark.parametrize("flag", ["--version", "--help"])
def test_help_and_version_that_can_be_written_exit_zero(flag):
    result = _sh(f"mh {flag}; echo rc=$?")
    assert result.stdout.splitlines()[-1] == "rc=0" and result.stderr == ""


@posix_only
@pytest.mark.parametrize("flag", ["--version", "--help"])
def test_help_and_version_with_standard_output_closed_print_on_standard_error_and_exit_zero(flag):
    # argparse falls back to standard error when standard output is closed (README, "Exit status").
    result = _sh(f"mh {flag} >&-; echo rc=$?")
    assert result.stdout.strip() == "rc=0"
    assert "measurement-honesty" in result.stderr


@needs_dev_full
@pytest.mark.parametrize("command", ["mh check", "mh expected 5", "mh nonsense", "mh expected 5 0.1 --alpha abc"])
def test_a_usage_error_with_unwritable_standard_error_ends_with_status_two(command):
    result = _sh(f"{command} 2>/dev/full >/dev/null; echo rc=$?")
    assert result.stdout.strip() == "rc=2"
    assert result.stderr == ""


@posix_only
@pytest.mark.parametrize("command", ["mh check", "mh expected 5", "mh nonsense", "mh expected 5 0.1 --alpha abc"])
def test_a_usage_error_with_closed_standard_error_ends_with_status_two(command):
    result = _sh(f"{command} 2>&-; echo rc=$?")
    assert result.stdout.strip().splitlines()[-1] == "rc=2"
    assert "Traceback" not in result.stdout


@needs_dev_full
def test_a_usage_error_with_both_streams_unwritable_ends_with_status_two():
    # Same note as for the other both-streams test: not a README promise.
    result = _sh("mh check >/dev/full 2>/dev/full; echo rc=$?")
    assert result.stdout.strip() == "rc=2"


# Closed standard output with an unwritable standard error, and closed standard error with an
# unwritable standard output (the second only matters on Python 3.10, whose argparse writes the
# usage text to the wrong stream). Neither stream can be written, so these are not README promises
# either; they exercise the two guards in main() that keep the interpreter's exit flush quiet.
@needs_dev_full
@pytest.mark.parametrize("args", ['check /nonexistent', 'expected 16 0.01', 'expected x 0.01', 'check'])
def test_closed_standard_output_with_unwritable_standard_error_ends_with_status_two(args):
    result = _sh(f"mh {args} >&- 2>/dev/full; echo rc=$?")
    assert result.stdout.strip() == "rc=2"


@needs_dev_full
@pytest.mark.parametrize("args", ["nonsense", "check", "expected 5", "--bogus", "expected 5 0.1 --alpha abc"])
def test_closed_standard_error_with_unwritable_standard_output_ends_with_status_two(args):
    result = _sh(f"mh {args} 2>&- >/dev/full; echo rc=$?")
    assert result.stdout.strip() == "rc=2"


def test_a_file_name_with_a_line_break_gives_a_one_line_message(tmp_path, capsys):
    code, _, err = run(capsys, "check", str(tmp_path / "a\nb"))
    assert code == 2
    assert err.count("\n") == 1
    assert "'" in err.splitlines()[0]


def test_importing_the_main_module_does_not_run_the_command():
    code = "import measurement_honesty.__main__ as m; print('imported', hasattr(m, 'main'))"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=_env(), check=False)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "imported True"


def test_python_dash_m_exit_codes_and_streams():
    cmd = [sys.executable, "-m", "measurement_honesty"]
    bad = subprocess.run([*cmd, "check", str(EXAMPLE)], capture_output=True, text=True, env=_env(), check=False)
    assert bad.returncode == 1
    assert bad.stdout.count("\n") == 7
    assert "record 3: MH004 missing-sample-size" in bad.stdout
    ok = subprocess.run([*cmd, "expected", "16", "0.01"], capture_output=True, text=True, env=_env(), check=False)
    assert ok.returncode == 0
    usage = subprocess.run([*cmd], capture_output=True, text=True, env=_env(), check=False)
    assert usage.returncode == 2
    assert "usage: measurement-honesty" in usage.stderr
