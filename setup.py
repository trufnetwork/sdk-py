from setuptools import setup
from setuptools.command.install import install
from setuptools.command.develop import develop
from setuptools.command.egg_info import egg_info
from setuptools.command.build_ext import build_ext
from setuptools.dist import Distribution

import os

# The bindings build only with this gopy release; scripts/check_gopy_version.py
# enforces it. gopy v0.4.10 does not compile with Go 1.25 or newer, so the
# install command builds it with Go 1.24.
GOPY_VERSION = "v0.4.10"
GOPY_INSTALL = f"GOTOOLCHAIN=go1.24.1 go install github.com/go-python/gopy@{GOPY_VERSION}"

def check_dependencies():
    if os.system('which go >/dev/null 2>&1') != 0:
        raise RuntimeError("Go is not installed. Install it from https://golang.org/doc/install")
    if os.system('which gopy >/dev/null 2>&1') != 0:
        raise RuntimeError(
            f"gopy is not installed. The build needs gopy {GOPY_VERSION}. Install it with:\n"
            f"    {GOPY_INSTALL}\n"
            "go install writes it to $GOBIN, or to $(go env GOPATH)/bin when GOBIN is not set. "
            "That directory must be on PATH."
        )

class CustomInstallCommand(install):
    def run(self):
        check_dependencies()
        if os.system('make gopy_build') != 0:
            raise RuntimeError("Failed to build gopy")
        print("Building SDK install")
        install.run(self)

class CustomDevelopCommand(develop):
    def run(self):
        check_dependencies()
        if os.system('make gopy_build') != 0:
            raise RuntimeError("Failed to build gopy")
        print("Building SDK develop")
        develop.run(self)

class CustomEggInfoCommand(egg_info):
    def run(self):
        check_dependencies()
        if os.system('make gopy_build') != 0:
            raise RuntimeError("Failed to build gopy")
        print("Building SDK egg_info")
        egg_info.run(self)

class CustomBuildExt(build_ext):
    def run(self):
        check_dependencies()
        print("Running gopy_build...")
        if os.system("make gopy_build") != 0:
            raise RuntimeError("gopy build failed")
        super().run()

class BinaryDistribution(Distribution):
    def has_ext_modules(self):
        return True

setup(
    distclass=BinaryDistribution,
    zip_safe=False, # for packages that include compiled extensions 
    cmdclass={
        'install': CustomInstallCommand,
        'develop': CustomDevelopCommand,
        'egg_info': CustomEggInfoCommand,
        'build_ext': CustomBuildExt,
    },
)