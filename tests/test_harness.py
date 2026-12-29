"""Finding out which Copilot CLI is installed."""

import os
import subprocess
import sys

import pytest

from copilapter import harness


@pytest.fixture(autouse=True)
def reset_probe_cache():
    harness._probe.cache_clear()
    yield
    harness._probe.cache_clear()


def script(tmp_path, text):
    path = tmp_path / "fixture.py"
    path.write_text(text, encoding="utf-8")
    return [sys.executable, str(path)]


@pytest.mark.parametrize(
    ("raw", "version"),
    [
        (b"GitHub Copilot CLI 1.0.129.\nRun 'copilot update' to check for updates.\n", (1, 0, 129)),
        (b"GitHub Copilot CLI 1.0.22-3\r\n", (1, 0, 22)),
        (b"", None),
        (b"1.0.129", None),
        (b"other tool 1.0.129", None),
        (b"\xff", None),
    ],
)
def test_parse_version(raw, version):
    assert harness.parse_version(raw) == version


@pytest.mark.parametrize(
    ("version", "expected"), [(None, False), ((0, 0, 400), True), ((1, 0, 21), True), ((1, 0, 22), False)]
)
def test_too_old(version, expected):
    assert harness.too_old(version) is expected


def test_the_probe_sees_no_credentials_and_leaves_the_profile_alone(tmp_path, monkeypatch):
    command = script(
        tmp_path,
        "import os,sys\n"
        "assert sys.argv[1:] == ['--version']\n"
        "assert 'UNUSUAL_CREDENTIAL_NAME' not in os.environ\n"
        "assert 'COPILOT_PROVIDER_API_KEY' not in os.environ\n"
        "assert os.getcwd() != os.environ['USERPROFILE']\n"
        "assert os.path.isdir(os.environ['COPILOT_HOME'])\n"
        "print('GitHub Copilot CLI 1.0.129.')\n",
    )
    monkeypatch.setenv("UNUSUAL_CREDENTIAL_NAME", "synthetic")
    monkeypatch.setenv("COPILOT_PROVIDER_API_KEY", "synthetic")
    before = dict(os.environ)
    assert harness.detect_version(command) == (1, 0, 129)
    assert os.environ == before


@pytest.mark.parametrize("text", ["print('GitHub Copilot CLI 1.0.129.'); raise SystemExit(1)", "print('x' * 4096)"])
def test_an_unreadable_answer_is_an_unknown_version(tmp_path, text):
    assert harness.detect_version(script(tmp_path, text)) is None


@pytest.mark.parametrize("error", [OSError("private"), subprocess.TimeoutExpired("private", 3)])
def test_a_failed_probe_is_an_unknown_version(monkeypatch, error):
    def fail(*_, **options):
        assert options["timeout"] == harness.VERSION_PROBE_SECONDS
        raise error

    monkeypatch.setattr(harness.subprocess, "run", fail)
    assert harness.detect_version(["nonexistent-fixture"]) is None


def test_an_updated_cli_is_asked_again(tmp_path):
    command = script(tmp_path, "print('GitHub Copilot CLI 1.0.20.')")
    assert harness.detect_version(command) == (1, 0, 20)
    script(tmp_path, "print('GitHub Copilot CLI 1.0.129, updated')")
    assert harness.detect_version(command) == (1, 0, 129)
