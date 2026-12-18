"""
Unit tests for scripts/check_gopy_version.py, the check `make gopy_build`
runs before `gopy gen`.

Most tests put a fake gopy, a shell script, alone on PATH and run the check.
None of them needs a node.
"""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "check_gopy_version.py"
INSTALL = "GOTOOLCHAIN=go1.24.1 go install github.com/go-python/gopy@v0.4.10"

pytestmark = pytest.mark.skipif(os.name == "nt", reason="the fake gopy is a shell script")


def run_check(path):
    """Run the check with PATH set to path."""
    env = dict(os.environ, PATH=path)
    return subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, env=env)


def fake_gopy(tmp_path, *lines):
    """Write a gopy that prints lines for any arguments; return its directory."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gopy = bin_dir / "gopy"
    quoted = " ".join(f"'{line}'" for line in lines)
    gopy.write_text(f"#!/bin/sh\nprintf '%s\\n' {quoted}\n")
    gopy.chmod(0o755)
    return str(bin_dir)


class TestCheckGopyVersion:
    def test_fails_when_gopy_is_missing(self, tmp_path):
        """Should stop with the install command when gopy is not on PATH"""
        result = run_check(str(tmp_path))
        assert result.returncode == 1
        assert "gopy is not on PATH" in result.stderr
        assert INSTALL in result.stderr

    def test_fails_on_another_version(self, tmp_path):
        """Should stop with the install command when gopy reports another version"""
        result = run_check(fake_gopy(tmp_path, "gopy version v0.6.1 (commit 0000000, built 2026-11-01)"))
        assert result.returncode == 1
        assert "is gopy v0.6.1, but the build needs gopy v0.4.10" in result.stderr
        assert INSTALL in result.stderr

    def test_passes_on_the_pinned_version(self, tmp_path):
        """Should pass when gopy reports v0.4.10"""
        result = run_check(fake_gopy(tmp_path, "gopy version v0.4.10"))
        assert result.returncode == 0, result.stderr
        assert "is gopy v0.4.10" in result.stdout

    def test_warns_when_the_version_is_unknown(self, tmp_path):
        """Should warn and let the build go on when no version can be read

        gopy v0.4.10 has no version command and prints its usage instead, so
        a wrapper script around it gives no version.
        """
        usage = ("gopy - ", "", "Commands:", "    gen         generate (C)Python language bindings for Go")
        result = run_check(fake_gopy(tmp_path, *usage))
        assert result.returncode == 0, result.stderr
        assert "cannot tell which gopy version" in result.stderr
        assert INSTALL in result.stderr

    def test_reads_the_version_go_install_recorded(self):
        """Should report the module version `go version -m` reads from the gopy on PATH"""
        gopy, go = shutil.which("gopy"), shutil.which("go")
        if gopy is None or go is None:
            pytest.skip("needs go and gopy on PATH")
        info = subprocess.run([go, "version", "-m", gopy], capture_output=True, text=True).stdout
        match = re.search(r"^\s*mod\s+github\.com/go-python/gopy\s+(v\S+)", info, re.M)
        if match is None:
            pytest.skip("the gopy on PATH is not a binary built by go install")
        result = run_check(os.environ["PATH"])
        assert f"is gopy {match.group(1)}" in result.stdout + result.stderr
        assert result.returncode == (0 if match.group(1) == "v0.4.10" else 1)

    def test_make_gopy_build_runs_the_check_first(self):
        """Should run the check before gopy_build deletes or generates anything"""
        if shutil.which("make") is None:
            pytest.skip("needs make")
        result = subprocess.run(["make", "-n", "gopy_build"], cwd=REPO, capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        assert result.stdout.splitlines()[0] == "python3 scripts/check_gopy_version.py"
