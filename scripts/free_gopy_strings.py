#!/usr/bin/env python3
"""Make the gopy-generated wrappers free every C string they return.

gopy v0.4.10 passes each string result to Python as a C string that the Go
side allocated with C.CString. The CPython wrapper frees it only for the
functions gopy registers through add_checked_string_function. Struct field
getters (such as Record.Value), slice and map element getters, functions
whose result is a named string type (such as GetType), and functions whose
only result is an error (such as WaitForTx) are registered through
add_function or add_checked_function instead, so every call leaks the string.

This script rewrites the generated build.py so that every char* result is
registered through add_checked_string_function. That wrapper frees the string
after Python has copied it, and also on the error path. Freeing is only safe
when the Go side returns a fresh C.CString, so the script first checks every
return statement of each such Go function. It exits non-zero when the
generated code does not have the shape it expects, so a gopy upgrade cannot
silently drop the fix.

Usage: python3 scripts/free_gopy_strings.py <gopy output dir>
Run it after `gopy gen` and before the generated Makefile runs build.py.
"""

import glob
import os
import re
import sys

# Every function registered with a char* result, whichever helper gopy used.
STRING_RESULT = re.compile(
    r"^(?:mod\.add_function\(|add_checked_function\(mod, |"
    r"add_checked_string_function\(mod, )'(\w+)', retval\('char\*'\)",
    re.M,
)
# Any spelling of a char* result. If it finds more than STRING_RESULT, one
# registration drifted from the exact form and would be left unfreed.
ANY_STRING_RESULT = re.compile(r"""retval\(\s*['"]\s*(?:const\s+)?char\s*\*\s*['"]\s*\)""")
NOT_FREED = re.compile(
    r"^(?:mod\.add_function\(|add_checked_function\(mod, )"
    r"('\w+', retval\('char\*'\))",
    re.M,
)
# The cleanup lines of gopy's add_checked_string_function helper.
FREE_ON_ERROR = "fn.set_failure_cleanup('if (retval != NULL) free(retval);')"
FREE_AFTER_CALL = "fn.after_call.add_cleanup_code('free(retval);')"
# A string getter every build has. If it is not freed after the rewrite,
# the format of build.py has changed.
CANARY = "exports_Record_Value_Get"


def fail(msg):
    sys.exit(f"free_gopy_strings: {msg}")


def go_functions(src):
    """Map each top-level Go function to (result type, body lines)."""
    funcs, cur = {}, None
    for line in src.splitlines():
        m = re.match(r"func (\w+)\(.*\) (\S.*?) ?\{$", line)
        if m:
            cur = m.group(1)
            funcs[cur] = (m.group(2), [])
        elif line == "}":
            cur = None
        elif cur:
            funcs[cur][1].append(line)
    return funcs


def returns_fresh_string(name, funcs, seen=()):
    """True if every return of the Go function is a new C.CString."""
    if name not in funcs or name in seen:
        return False
    result, body = funcs[name]
    rets = [m.group(1).strip() for m in (re.match(r"\s*return (.+)$", l) for l in body) if m]
    if result != "*C.char" or not rets:
        return False
    for expr in rets:
        if expr.startswith("C.CString("):
            continue
        # gopy's error path: estr := C.CString(err.Error()) ... return estr.
        # Refused if the body frees it first: the wrapper would free it again.
        if re.fullmatch(r"\w+", expr) and any(
            re.match(rf"\s*{expr} := C\.CString\(", l) for l in body
        ) and not any(re.search(rf"C\.free\(\s*unsafe\.Pointer\(\s*{expr}\s*\)\s*\)", l) for l in body):
            continue
        # A helper such as errorGoToPy that itself returns new C strings.
        call = re.fullmatch(r"(\w+)\(.*\)", expr)
        if call and returns_fresh_string(call.group(1), funcs, seen + (name,)):
            continue
        return False
    return True


def main():
    if len(sys.argv) != 2:
        fail("usage: free_gopy_strings.py <gopy output dir>")
    out = sys.argv[1]
    build_path = os.path.join(out, "build.py")
    with open(build_path, encoding="utf-8") as f:
        build = f.read()
    go_src = ""
    for path in sorted(glob.glob(os.path.join(out, "*.go"))):
        with open(path, encoding="utf-8") as f:
            go_src += f.read() + "\n"

    if FREE_ON_ERROR not in build or FREE_AFTER_CALL not in build:
        fail(f"{build_path}: add_checked_string_function no longer frees retval as expected")
    names = STRING_RESULT.findall(build)
    if len(names) != build.count("retval('char*')") or len(names) != len(ANY_STRING_RESULT.findall(build)):
        fail(f"{build_path}: a char* result is registered in a form this script does not know")

    funcs = go_functions(go_src)
    unsafe = [n for n in names if not returns_fresh_string(n, funcs)]
    if unsafe:
        fail(
            "these functions may return a C string that is not a fresh C.CString, "
            "so freeing it could crash: " + ", ".join(sorted(unsafe))
        )

    build, rewritten = NOT_FREED.subn(r"add_checked_string_function(mod, \1", build)
    if f"add_checked_string_function(mod, '{CANARY}', retval('char*')" not in build:
        fail(f"{build_path}: {CANARY} is not registered through add_checked_string_function")
    with open(build_path, "w", encoding="utf-8") as f:
        f.write(build)
    print(
        f"free_gopy_strings: {len(names)} string results freed by the wrappers "
        f"({rewritten} rewritten in {build_path})"
    )


if __name__ == "__main__":
    main()
