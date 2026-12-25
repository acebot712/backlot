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

elements: list[dict] = []  # filled by load_elements() when the server starts, as Jobs, Scenes and Films are
MENTION_RE = re.compile(r"@([A-Za-z0-9_]+)")
KINDS = ("character", "location", "prop")


def load_elements():
    """Read the saved Elements. The same list is kept, since other modules hold on to it."""
    elements[:] = json.loads(ELEMENTS_FILE.read_text()) if ELEMENTS_FILE.exists() else []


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


def _checked_name(name, but=None):
    """The name without its @, refused when it is not a valid name or another Element (not `but`) already has it."""
    name = name.strip().lstrip("@")
    if not re.fullmatch(r"[A-Za-z0-9_]{1,32}", name):
        raise Refused(400, "Names use letters, numbers and _ only (no spaces), up to 32 characters.")
    if any(e["name"].lower() == name.lower() for e in elements if e is not but):
        raise Refused(400, f"@{name} already exists.")
    return name


def _private_copy(name, image):
    """An Element keeps a private copy of its image, so deleting the original result does not break it."""
    src = media.file_in(image, UPLOAD_DIR, IMAGE_DIR)
    if not src:
        raise Refused(400, "Image not found.")
    dest = UPLOAD_DIR / f"element_{name.lower()}_{uuid.uuid4().hex[:6]}{src.suffix.lower()}"
    shutil.copy2(src, dest)
    return dest


def add(name, kind, image):
    """Save a new Element from an upload or a generated image; it keeps a private copy of the image."""
    name = _checked_name(name)
    if kind not in KINDS:
        raise Refused(400, "Type must be character, location or prop.")
    e = {"id": uuid.uuid4().hex, "name": name, "kind": kind, "image": str(_private_copy(name, image)), "created": time.time()}
    elements.append(e)
    save_elements()
    return e


def update(eid, name=None, kind=None, image=None):
    """Change an Element's name, type or image (each optional). Returns (the Element, the image file it no longer
    uses or None), or None when there is no Element with that id. A new name means prompts written with the old
    @Name no longer find it; Generations already made are not affected."""
    e = next((x for x in elements if x["id"] == eid), None)
    if not e:
        return None
    new_name = e["name"] if name is None else _checked_name(name, but=e)
    if kind is not None and kind not in KINDS:
        raise Refused(400, "Type must be character, location or prop.")
    replaced = None
    if image is not None and media.file_in(image, UPLOAD_DIR, IMAGE_DIR) != media.file_in(e["image"], UPLOAD_DIR, IMAGE_DIR):
        replaced, e["image"] = e["image"], str(_private_copy(new_name, image))
    e["name"], e["kind"] = new_name, kind or e["kind"]
    save_elements()
    return e, replaced


def delete(eid):
    """Remove an Element; False when there is none with that id."""
    for e in elements:
        if e["id"] == eid:
            elements.remove(e)
            save_elements()
            return True
    return False
