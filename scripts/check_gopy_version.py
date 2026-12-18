#!/usr/bin/env python3
"""Stop the build when gopy is missing or is not the pinned release, v0.4.10.

The build relies on what gopy v0.4.10 generates:

* the generated Go code imports the gopyh package, which comes from the gopy
  module go.mod pins at v0.4.10;
* scripts/free_gopy_strings.py rewrites the build.py that v0.4.10 generates
  and exits when that file has a different shape;
* the Makefile patches _trufnetwork_sdk_c_bindings.so, the name v0.4.10 gives
  the extension. gopy v0.6 names it after the interpreter instead, such as
  _trufnetwork_sdk_c_bindings.cpython-312-x86_64-linux-gnu.so.

gopy v0.4.10 has no `version` command, so this reads the module version that
`go install` records in the binary (`go version -m`). When the binary carries
no such version, it falls back to the output of `gopy version`, a command
gopy v0.6 has.

When neither gives a version, for example when the gopy on PATH is a wrapper
script that runs the real binary, this prints a warning and lets the build go
on unchecked, as it did before this check existed.

gopy v0.4.10 depends on golang.org/x/tools v0.16.0, which does not compile
with Go 1.25 or newer, so the install command below builds it with Go 1.24.

Usage: python3 scripts/check_gopy_version.py
Run it before `gopy gen`.
"""

import re
import shutil
import subprocess
import sys

GOPY_VERSION = "v0.4.10"
INSTALL = f"GOTOOLCHAIN=go1.24.1 go install github.com/go-python/gopy@{GOPY_VERSION}"
VERSION = re.compile(r"\bv\d+\.\d+\.\d+[\w.+-]*")


def fail(msg, *notes):
    """Exit with msg, the install command, then any notes, one per line."""
    lines = [f"check_gopy_version: {msg}", f"Install gopy {GOPY_VERSION} with:", f"    {INSTALL}"]
    sys.exit("\n".join(lines + list(notes)))


def warn(msg):
    """Print msg and the install command on stderr, then return."""
    lines = [f"check_gopy_version: {msg}", f"If the build fails, install gopy {GOPY_VERSION} with:", f"    {INSTALL}"]
    print("\n".join(lines), file=sys.stderr)


def output(args):
    """Return what args prints on stdout, or "" if it cannot run or fails."""
    try:
        result = subprocess.run(args, capture_output=True, text=True)
    except OSError:
        return ""
    return result.stdout if result.returncode == 0 else ""


def gopy_version(path):
    """Return the version of the gopy binary at path, or None if unknown."""
    # go version -m prints the main module as "mod <path> <version> <sum>".
    for line in output(["go", "version", "-m", path]).splitlines():
        fields = line.split()
        if fields[:2] == ["mod", "github.com/go-python/gopy"] and len(fields) > 2:
            if fields[2] != "(devel)":
                return fields[2]
    match = VERSION.search(output([path, "version"]))
    return match.group(0) if match else None


def main():
    path = shutil.which("gopy")
    if path is None:
        fail(
            "gopy is not on PATH.",
            "go install writes it to $GOBIN, or to $(go env GOPATH)/bin when GOBIN "
            "is not set. That directory must be on PATH.",
        )
    found = gopy_version(path)
    if found is None:
        warn(f"cannot tell which gopy version {path} is, so the build goes on without this check.")
        return
    if found != GOPY_VERSION:
        fail(
            f"{path} is gopy {found}, but the build needs gopy {GOPY_VERSION}. "
            "Other versions generate files the build does not expect."
        )
    print(f"check_gopy_version: {path} is gopy {found}")


if __name__ == "__main__":
    main()
