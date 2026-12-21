"""Everything setup knows about the machine, read in one place.

This is the only module that asks the operating system about hardware. Adding Windows or Linux later means
teaching gather() and support_problem() about them here; the plan and the command line stay as they are.
Reading facts never changes anything on disk.
"""
import os
import platform
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

GIB = 1024 ** 3
MIN_MACOS = (14, 0)  # MLX ships wheels for macOS 14 and later
UNSUPPORTED = ("v1 needs an Apple Silicon Mac (M1 or newer). The video model and the planner run on MLX, "
               "which exists only there. Windows and Linux are planned for a later version.")


@dataclass(frozen=True)
class MachineFacts:
    system: str           # "macos", "linux", "windows" or what platform.system() says
    arch: str             # the hardware, not the Python build: an Apple Silicon Mac reads arm64 even under Rosetta
    apple_silicon: bool
    memory_bytes: int
    os_version: str       # "15.3" on macOS; "" when unknown
    free_bytes: int       # free space on the disk that will hold the models
    disk_path: Path       # the folder free_bytes was measured at

    @property
    def memory_gb(self):
        """Memory as Apple sells it: 16, 24, 32, 48 ..."""
        return round(self.memory_bytes / GIB)


def _sysctl(name):
    try:
        return subprocess.run(["sysctl", "-n", name], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _memory_bytes(system):
    if system == "macos":
        v = _sysctl("hw.memsize")
        if v.isdigit():
            return int(v)
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (ValueError, OSError, AttributeError):
        return 0


def existing_parent(path):
    """The nearest folder that exists at or above path (model storage may not exist before install)."""
    p = Path(path).expanduser().absolute()
    while not p.exists() and p != p.parent:
        p = p.parent
    return p


def free_bytes(path):
    return shutil.disk_usage(existing_parent(path)).free


def gather(target):
    """Read this machine's facts; free disk is measured where the models will go (target)."""
    raw = platform.system()
    system = {"Darwin": "macos", "Linux": "linux", "Windows": "windows"}.get(raw, raw.lower())
    arch = platform.machine().lower()
    apple_silicon = False
    os_version = platform.release()
    if system == "macos":
        os_version = platform.mac_ver()[0]
        apple_silicon = arch == "arm64" or _sysctl("hw.optional.arm64") == "1"
        if apple_silicon:
            arch = "arm64"
    where = existing_parent(target)
    return MachineFacts(system=system, arch=arch, apple_silicon=apple_silicon, memory_bytes=_memory_bytes(system),
                        os_version=os_version, free_bytes=shutil.disk_usage(where).free, disk_path=where)


def support_problem(facts):
    """Why this machine cannot run v1, or None when it can."""
    if facts.system != "macos" or not facts.apple_silicon:
        return UNSUPPORTED
    return None


def warnings(facts):
    """Things worth saying that do not stop the install."""
    out = []
    if facts.system == "macos" and facts.os_version:
        try:
            version = tuple(int(x) for x in facts.os_version.split(".")[:2])
        except ValueError:
            version = None
        if version and version < MIN_MACOS:
            out.append(f"macOS {facts.os_version} is older than {MIN_MACOS[0]}; the video model may not run. "
                       "Updating macOS first is safest.")
    return out


def describe_chip(facts):
    if facts.system == "macos":
        return "Apple Silicon" if facts.apple_silicon else "Intel"
    return facts.arch or "unknown"


def describe_os(facts):
    names = {"macos": "macOS", "linux": "Linux", "windows": "Windows"}
    return f"{names.get(facts.system, facts.system)} {facts.os_version}".strip()
