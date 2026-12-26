"""Where everything lives: the config file, test mode, the port and Backlot's folders."""
import os
import tomllib
from pathlib import Path

import config

APP_DIR = Path(__file__).resolve().parent.parent  # this repo (Backlot's folder); config.json lives here
# STUDIO_TEST=1: a separate test server (port 8766 or STUDIO_TEST_PORT, state in .test/) where FLUX and LTX are replaced by
# instant ffmpeg stand-ins, for checking code paths without loading the real models. It has its own config in .test/
# with every location under .test/, so it never reads or writes the real Library or outputs.
TEST_MODE = os.environ.get("STUDIO_TEST") == "1"
NAME = "Backlot"


def installed_version():
    """This copy's version, from pyproject.toml beside the code: `backlot update` changes that file, where the version
    recorded when the command was installed would stay at the first one."""
    try:
        return tomllib.loads((APP_DIR / "pyproject.toml").read_text())["project"]["version"]
    except (OSError, KeyError, ValueError):
        return "unknown"


VERSION = installed_version()
PORT = int(os.environ.get("STUDIO_TEST_PORT", "8766")) if TEST_MODE else int(os.environ.get("BACKLOT_PORT", "8765"))
# STUDIO_TEST_DIR (test mode only): another folder for that state, so a test that runs in its own Python (queue_test.py and
# the like) keeps its own and never shares .test/ with a test server or another test.
TEST_DIR = Path(os.environ["STUDIO_TEST_DIR"]) if TEST_MODE and os.environ.get("STUDIO_TEST_DIR") else APP_DIR / ".test"
CONFIG_FILE = (TEST_DIR if TEST_MODE else APP_DIR) / "config.json"
CFG = config.load(CONFIG_FILE, migrate=not TEST_MODE)
LIBRARY_DIR = CFG["library"]
IMAGE_DIR = CFG["images"]
VIDEO_DIR = CFG["videos"]
UPLOAD_DIR = LIBRARY_DIR / "uploads"
LTX_DIR = CFG["ltx_runner"]
LTX_MODEL = CFG["ltx_model"]
PLANNER_MODEL = CFG["planner_model"]
SOUND_DIR = CFG["sound_runner"]  # the MMAudio checkout (Add sound); its Python is SOUND_DIR/.venv/bin/python
SOUND_MODEL = CFG["sound_model"]
ENHANCE_MODEL = CFG["enhance_model"]  # the planner's model unless config.json names another for Improve
STATE_FILE = LIBRARY_DIR / "jobs.json"
ELEMENTS_FILE = LIBRARY_DIR / "elements.json"
SCENES_FILE = STATE_FILE.with_name("scenes.json")  # Scenes live alongside jobs
STATIC = APP_DIR / "static"
PLANNER = APP_DIR / "planner.py"
SOUNDTRACK = APP_DIR / "soundtrack.py"
DIRECTOR_SYSTEM = APP_DIR / "director_system.txt"

for d in (LIBRARY_DIR, VIDEO_DIR, UPLOAD_DIR, IMAGE_DIR):
    d.mkdir(parents=True, exist_ok=True)
