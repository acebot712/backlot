"""Elements: saved characters, locations and props, used by @Name in any prompt."""
import json
import re
import shutil
import time
import uuid

from . import media
from .errors import Refused
from .settings import ELEMENTS_FILE, IMAGE_DIR, UPLOAD_DIR
from .storage import write_json

elements: list[dict] = json.loads(ELEMENTS_FILE.read_text()) if ELEMENTS_FILE.exists() else []
MENTION_RE = re.compile(r"@([A-Za-z0-9_]+)")
KINDS = ("character", "location", "prop")


def save_elements():
    write_json(ELEMENTS_FILE, json.dumps(elements, indent=1), unique=False)


def mentioned(prompt):
    names = {e["name"].lower(): e for e in elements}
    out = []
    for m in MENTION_RE.finditer(prompt):
        e = names.get(m.group(1).lower())
        if e and e not in out:
            out.append(e)
    return out


def plain_names(text):
    """@Mika -> Mika for text that goes to the planner (the element images are added later)."""
    return MENTION_RE.sub(lambda m: m.group(1), text)


def add(name, kind, image):
    """Save a new Element from an upload or a generated image; it keeps a private copy of the image."""
    name = name.strip().lstrip("@")
    if not re.fullmatch(r"[A-Za-z0-9_]{1,32}", name):
        raise Refused(400, "Names use letters, numbers and _ only (no spaces), up to 32 characters.")
    if kind not in KINDS:
        raise Refused(400, "Type must be character, location or prop.")
    if any(e["name"].lower() == name.lower() for e in elements):
        raise Refused(400, f"@{name} already exists.")
    src = media.file_in(image, UPLOAD_DIR, IMAGE_DIR)
    if not src:
        raise Refused(400, "Image not found.")
    dest = UPLOAD_DIR / f"element_{name.lower()}_{uuid.uuid4().hex[:6]}{src.suffix.lower()}"
    shutil.copy2(src, dest)  # keep a private copy so deleting the original result does not break the element
    e = {"id": uuid.uuid4().hex, "name": name, "kind": kind, "image": str(dest), "created": time.time()}
    elements.append(e)
    save_elements()
    return e


def delete(eid):
    """Remove an Element; False when there is none with that id."""
    for e in elements:
        if e["id"] == eid:
            elements.remove(e)
            save_elements()
            return True
    return False
