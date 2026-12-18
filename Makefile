UNAME_S := $(shell uname)

# gopy v0.4.10 emits `typedef uint8_t bool;` into the bindings. C23 makes
# `bool` a keyword, so that line fails ("two or more data types in
# declaration specifiers") on any compiler that defaults to C23, such as
# GCC 15 on Ubuntu 26.04. Build the bindings as C17. `go env CC` keeps any
# CC the caller set, and both the cgo build and the final link use it.
export CC := $(shell go env CC) -std=gnu17

# On macOS and Linux, decouple both gopy artifacts from a specific
# libpython:
#   * `-dynamic-link=true` switches the #cgo LDFLAGS in the generated .go
#     file from `-L... -lpython3.12` to LDSHARED-derived flags
#     (`-undefined dynamic_lookup` on macOS, `-shared` plus the build
#     Python's own linker flags on Linux), so the Go .so defers Python
#     symbols to whoever loads it.
#   * Overriding LDFLAGS for the gopy-emitted sub-make does the same for
#     the gcc step that links the Python C extension wrapper
#     (`_trufnetwork_sdk_c_bindings.so`); otherwise gopy hard-codes
#     `pycfg.LdFlags` regardless of `-dynamic-link`, leaving the wrapper
#     bound to the build-time libpython. On macOS that triggers the
#     Homebrew SIGSEGV the PR is meant to prevent; on Linux both .so files
#     carry `NEEDED libpython3.12.so.1.0` and fail to load under a Python
#     that has no shared libpython (such as the manylinux interpreters).
# LDSHARED carries flags that cgo rejects by default (`-undefined
# dynamic_lookup` on macOS, `-fwrapv` in Ubuntu's system Python), so
# widen the allow regex too. Windows keeps the default: a DLL cannot leave
# Python symbols unresolved.
ifeq ($(UNAME_S),Darwin)
DYNAMIC_LINK_FLAG := -dynamic-link=true
export CGO_LDFLAGS_ALLOW := .*
# IMPORTANT: pass LDFLAGS as a make command-line argument, not as an env
# var prefix. The gopy-emitted Makefile defines `LDFLAGS = ...` itself,
# and Make precedence gives Makefile assignments priority over env vars
# (command-line args win over both). `LDFLAGS=... make build` would be
# silently ignored.
# `-headerpad_max_install_names` leaves room in the extension's load
# commands for the install_name_tool rewrites in gopy_build. Without it the
# x86_64 link has too little room and install_name_tool stops with "larger
# updated load commands do not fit".
SUBMAKE_BUILD := make build LDFLAGS="-undefined dynamic_lookup -Wl,-flat_namespace -Wl,-headerpad_max_install_names"
else ifeq ($(UNAME_S),Linux)
DYNAMIC_LINK_FLAG := -dynamic-link=true
export CGO_LDFLAGS_ALLOW := .*
# An empty LDFLAGS drops `pycfg.LdFlags` (`-L... -lpython3.12` plus the
# build Python's extra libraries): GNU ld leaves undefined symbols in a
# shared object for the dynamic loader, which resolves them from the
# interpreter that imports the extension.
SUBMAKE_BUILD := make build LDFLAGS=
else
SUBMAKE_BUILD := make build
endif

# gopy's own template emits a Windows-only line to fix pybindgen's PyInit_
# declaration (see the "windows-only sed hack" comment it generates), but
# indents that one recipe line with two spaces instead of a tab, which GNU
# Make rejects as "missing separator" before it ever reaches a shell. This
# is gopy's bug, not ours: the line either doesn't exist (Linux/macOS
# targets never emit it) or is well-formed once fixed upstream, so the
# check below is content-matched and OS-gated to stay a no-op everywhere
# except an affected Windows build.
ifeq ($(OS),Windows_NT)
WINGOPY_PYINIT_FIX := sed -i 's|^  sed -i "s/ PyInit_/|\tsed -i "s/ PyInit_/|' src/trufnetwork_sdk_c_bindings/Makefile
else
WINGOPY_PYINIT_FIX := true
endif

# gopy v0.4.10 frees a returned C string only for some functions: struct
# field getters such as Record.Value leak one string on every read.
# scripts/free_gopy_strings.py rewrites the generated build.py so the
# wrapper frees every returned string, and fails the build if the generated
# code no longer has the shape it expects.
#
# Both that script and the patchelf/install_name_tool steps below expect the
# output of gopy v0.4.10, so scripts/check_gopy_version.py stops the build
# first when the gopy on PATH is missing or reports any other version.
gopy_build:
	python3 scripts/check_gopy_version.py
	rm -f src/trufnetwork_sdk_c_bindings/*.so src/trufnetwork_sdk_c_bindings/*.pyd src/trufnetwork_sdk_c_bindings/*.dll
	gopy gen -output=src/trufnetwork_sdk_c_bindings -vm=python3 -name=trufnetwork_sdk_c_bindings $(DYNAMIC_LINK_FLAG) ./bindings
	@$(WINGOPY_PYINIT_FIX)
	python3 scripts/free_gopy_strings.py src/trufnetwork_sdk_c_bindings
	cd src/trufnetwork_sdk_c_bindings && \
	$(SUBMAKE_BUILD)
	if [ `uname` = "Linux" ]; then \
		set -e; \
		patchelf --set-rpath '$$ORIGIN' src/trufnetwork_sdk_c_bindings/_trufnetwork_sdk_c_bindings.so; \
		for f in src/trufnetwork_sdk_c_bindings/_trufnetwork_sdk_c_bindings.so \
		         src/trufnetwork_sdk_c_bindings/trufnetwork_sdk_c_bindings_go.so; do \
			if readelf -d "$$f" | grep -E 'NEEDED.*libpython' >/dev/null; then \
				echo "FATAL: $$f still needs libpython. It will not load under a Python built without a shared libpython, such as the manylinux interpreters. Verify -dynamic-link=true and the LDFLAGS sub-make override are taking effect."; \
				exit 1; \
			fi; \
		done; \
	elif [ `uname` = "Darwin" ]; then \
		set -e; \
		install_name_tool -id @loader_path/trufnetwork_sdk_c_bindings_go.so \
			src/trufnetwork_sdk_c_bindings/trufnetwork_sdk_c_bindings_go.so; \
		GO_SO_OLD=`otool -L src/trufnetwork_sdk_c_bindings/_trufnetwork_sdk_c_bindings.so | awk '/trufnetwork_sdk_c_bindings_go\.so/ {print $$1; exit}'`; \
		if [ -z "$$GO_SO_OLD" ]; then \
			echo "FATAL: _trufnetwork_sdk_c_bindings.so does not reference trufnetwork_sdk_c_bindings_go.so"; exit 1; \
		fi; \
		install_name_tool -change "$$GO_SO_OLD" @loader_path/trufnetwork_sdk_c_bindings_go.so \
			src/trufnetwork_sdk_c_bindings/_trufnetwork_sdk_c_bindings.so; \
		install_name_tool -add_rpath @loader_path \
			src/trufnetwork_sdk_c_bindings/_trufnetwork_sdk_c_bindings.so; \
		echo "=== otool -L (post-fix) ==="; \
		otool -L src/trufnetwork_sdk_c_bindings/_trufnetwork_sdk_c_bindings.so; \
		otool -L src/trufnetwork_sdk_c_bindings/trufnetwork_sdk_c_bindings_go.so; \
		for f in src/trufnetwork_sdk_c_bindings/_trufnetwork_sdk_c_bindings.so \
		         src/trufnetwork_sdk_c_bindings/trufnetwork_sdk_c_bindings_go.so; do \
			if otool -L "$$f" | grep -E 'Python\.framework|libpython' >/dev/null; then \
				echo "FATAL: $$f still references Python (Python.framework or libpython). This will SIGSEGV under non-build-time Python interpreters (Homebrew/conda/uv). Verify -dynamic-link=true and the LDFLAGS sub-make override are taking effect."; \
				exit 1; \
			fi; \
		done; \
	fi