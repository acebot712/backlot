"""Recipes: a Generation's prompt, settings and seed as plain text to copy, and pasted text read back into a request.

A Recipe is plain text: a header line, then "Field: value" lines. A value that runs over several lines continues on
lines indented by two spaces. Elements appear by @name only; images the Creator supplied appear as "(your image)";
no file path ever appears. Pasting only returns the request the page would send; nothing is queued.
"""
import re

from .director import PLAN_KEYS
from .elements import MENTION_RE, elements
from .errors import Refused
from . import models
from .presets import CAMERAS, COLORS, GENRES, LANGUAGES, LEGACY_VIDEO, STYLES, TEMPOS, check_image_settings, check_video_settings

RECIPE_VERSION = 1
RECIPE_HEADER_RE = re.compile(r"Backlot Recipe v(\S+)", re.I)
YOUR_IMAGE = "(your image)"
RECIPE_KINDS = {"image": "image", "video": "video", "director": "director shot"}
IMAGE_PRESETS = ["style", "genre", "color"]
VIDEO_PRESETS = ["style", "genre", "color", "tempo", "camera", "language"]
PLAN_LABELS = {"title": "Plan title", "camera_move": "Plan camera move", "start_frame": "Plan start frame",
               "final_frame": "Plan final frame", "motion": "Plan motion", "why": "Plan why"}
PRESET_CHOICES = {"style": list(STYLES), "genre": GENRES, "color": list(COLORS), "tempo": list(TEMPOS),
                  "camera": list(CAMERAS), "language": LANGUAGES}
# field label -> request key, per kind, in the order they are written
RECIPE_FIELDS = {
    "image": [("Prompt", "prompt"), ("Aspect ratio", "size"), ("Quality", "quality"), ("Model", "model"), ("Seed", "seed"),
              *((k.capitalize(), k) for k in IMAGE_PRESETS), ("References", "refs"), ("Painted area", "mask"), ("Elements", "elements")],
    "video": [("Prompt", "prompt"), ("Aspect ratio", "size"), ("Resolution", "res"), ("Frame rate", "fps"), ("Seconds", "seconds"),
              ("Quality", "quality"), ("Model", "model"), ("Seed", "seed"), *((k.capitalize(), k) for k in VIDEO_PRESETS),
              ("Start image", "image"), ("End image", "end_image"), ("Look image", "look_image"), ("Elements", "elements")],
    "director": [("Who", "who"), ("Where", "where"), ("What", "what"), ("Aspect ratio", "size"), ("Resolution", "res"),
                 ("Frame rate", "fps"), ("Seconds", "seconds"), ("Quality", "quality"), ("Seed", "seed"),
                 *((k.capitalize(), k) for k in VIDEO_PRESETS), ("Elements", "elements"),
                 *((label, "plan." + k) for k, label in PLAN_LABELS.items())],
}
IMAGE_SLOTS = {"image": "Start image", "end_image": "End image", "look_image": "Look image"}


def recipe_elements(texts):
    """Element names written with @ in the given texts, first mention first, as typed."""
    seen, out = set(), []
    for t in texts:
        for m in MENTION_RE.finditer(t or ""):
            if m.group(1).lower() not in seen:
                seen.add(m.group(1).lower())
                out.append(m.group(1))
    return out


def recipe_text(job):
    """The Recipe of a finished Generation, built from its stored params and seed."""
    kind, p = job["type"], job["params"]
    vals = dict(p, seed=job["seed"])
    if kind == "director":
        vals.update({"plan." + k: (p.get("plan") or {}).get(k, "") for k in PLAN_KEYS})
        names = recipe_elements([p.get("who"), p.get("where"), p.get("what")])
    else:
        names = recipe_elements([p.get("prompt")])
    lines = [f"Backlot Recipe v{RECIPE_VERSION}", f"Kind: {RECIPE_KINDS[kind]}"]
    for label, key in RECIPE_FIELDS[kind]:
        v = vals.get(key)
        if key == "elements":
            v = ", ".join("@" + n for n in names) or "none"
        elif key == "refs":
            v = ", ".join(YOUR_IMAGE for _ in v or []) or "none"
        elif key == "mask":
            if not v:
                continue
            v = YOUR_IMAGE
        elif key in IMAGE_SLOTS:
            v = YOUR_IMAGE if v else "none"
        elif key == "model":
            made = "image" if kind == "image" else "video"  # a Director Shot and an Extend name a video Model
            v = models.names(made).get(v or models.DEFAULT[made], v)
        elif key == "size" and v == "ref":
            v = "match first reference"
        elif key == "size":
            v = LEGACY_VIDEO.get(v, v) if kind != "image" else v
        elif key in PRESET_CHOICES and v in (None, ""):
            v = "auto"
        v = "" if v is None else str(v)
        lines.append(f"{label}: " + "\n  ".join(v.splitlines() or [""]))
    return "\n".join(lines) + "\n"


def cannot_copy(job):
    """Why this Generation has no Recipe, as one sentence, or None when it has one."""
    if not job or job["type"] not in RECIPE_KINDS or job["status"] != "done":
        return "Only finished images, videos and Director Shots have a Recipe."
    return None


def recipe_fail(reason):
    raise Refused(400, "Not loaded: " + reason)


def recipe_fields(text):
    """Split pasted text into (version, {lowercase field label: (label, value)}), or fail with a plain reason."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    i = 0
    while i < len(lines) and not lines[i].strip():
        i += 1
    m = RECIPE_HEADER_RE.fullmatch(lines[i].strip()) if i < len(lines) else None
    if not m:
        recipe_fail(f"this is not a Backlot Recipe. A Recipe starts with the line \"Backlot Recipe v{RECIPE_VERSION}\".")
    if m.group(1) != str(RECIPE_VERSION):
        recipe_fail(f"this Recipe is version {m.group(1)}, and this Backlot reads Recipe version {RECIPE_VERSION} only.")
    fields, key, blanks = {}, None, 0
    for n, line in enumerate(lines[i + 1:], start=i + 2):
        if not line.strip():
            blanks += 1
            continue
        if line.startswith((" ", "\t")):
            if key is None:
                recipe_fail(f"line {n} is indented but no field comes before it.")
            label, val = fields[key]
            fields[key] = (label, val + "\n" * (blanks + 1) + (line[2:] if line.startswith("  ") else line.lstrip()))
            blanks = 0
            continue
        blanks = 0
        label, sep, val = line.partition(":")
        if not sep or not label.strip():
            recipe_fail(f"line {n} should look like \"Field: value\" but reads \"{line.strip()[:60]}\".")
        key = label.strip().lower()
        if key in fields:
            recipe_fail(f"the field \"{label.strip()}\" appears twice.")
        fields[key] = (label.strip(), val.strip())
    return int(m.group(1)), fields


def recipe_parse(text):
    """Turn pasted Recipe text into the request the page would send to make the Generation again."""
    _, fields = recipe_fields(text)
    kind_label = fields.pop("kind", (None, ""))[1].lower()
    kind = next((k for k, v in RECIPE_KINDS.items() if v == kind_label or k == kind_label), None)
    if not kind:
        recipe_fail("the Kind must be " + ", ".join(f"\"{v}\"" for v in RECIPE_KINDS.values()) + ".")
    known = {label.lower(): key for label, key in RECIPE_FIELDS[kind]}
    for k, (label, _) in fields.items():
        if k not in known:
            recipe_fail(f"\"{label}\" is not a field of a {RECIPE_KINDS[kind]} Recipe.")
    vals = {known[k]: v for k, (_, v) in fields.items()}
    warnings, reattach = [], []

    if kind == "image":
        req = {"prompt": "", "size": "1:1", "quality": "fast", "model": "flux", "seed": -1, "refs": []}
        presets = IMAGE_PRESETS
    else:
        req = {"size": "16:9", "res": "720p", "fps": 24, "quality": "draft", "seconds": "5" if kind == "director" else "4", "seed": -1}
        req.update({"who": "", "where": "", "what": ""} if kind == "director" else
                   {"prompt": "", "model": "ltx", "image": None, "end_image": None, "look_image": None})
        presets = VIDEO_PRESETS
    req.update({k: "auto" for k in presets})

    for key in ("prompt", "who", "where", "what"):
        if key in req:
            req[key] = vals.get(key, "")
            if not req[key].strip():
                recipe_fail(f"the {key.capitalize()} is empty.")
    if "size" in vals:
        req["size"] = "ref" if vals["size"].lower() == "match first reference" else vals["size"]
    if "quality" in vals:
        req["quality"] = vals["quality"].lower()
    if "model" in vals:
        m = vals["model"].strip().lower()
        req["model"] = next((k for k, name in models.names("image" if kind == "image" else "video").items() if m in (k, name.lower())), None)
        if req["model"] is None:
            recipe_fail(f"the Model \"{vals['model']}\" is not one this Backlot knows.")
    if "res" in vals:
        req["res"] = vals["res"].lower()
    if "seconds" in vals:
        req["seconds"] = vals["seconds"].lower().removesuffix("seconds").removesuffix("s").strip()
    if "fps" in vals:
        try:
            req["fps"] = int(vals["fps"].lower().removesuffix("fps").strip())
        except ValueError:
            recipe_fail(f"the Frame rate \"{vals['fps']}\" is not a number.")
    if "seed" in vals:
        s = vals["seed"].lower()
        if s in ("random", "auto", "-1"):
            req["seed"] = -1
        elif s.isdigit():
            req["seed"] = int(s)
        else:
            recipe_fail(f"the Seed \"{vals['seed']}\" is not a whole number.")
    for k in presets:
        v = vals.get(k, "auto").strip()
        match = next((c for c in PRESET_CHOICES[k] if c.lower() == v.lower()), None)
        if v.lower() in ("auto", "none", ""):
            continue
        if match is None:
            warnings.append(f"{k.capitalize()} \"{v}\" is not one this Backlot knows, so it is set to auto.")
        else:
            req[k] = match

    # settings must be ones the studio accepts, same rules as making the Generation
    if kind == "image":
        try:
            check_image_settings(req)
        except Refused:
            recipe_fail("the Aspect ratio or Quality is not one Backlot knows.")
    else:
        try:
            check_video_settings(req)
        except Refused as e:
            recipe_fail(e.detail[0].lower() + e.detail[1:])

    # images the Creator supplied are never in a Recipe: list each one to attach again
    if kind == "image":
        refs = [x.strip() for x in vals.get("refs", "none").split(",") if x.strip() and x.strip().lower() != "none"]
        if refs:
            reattach.append({"field": "refs", "label": "Reference image", "count": len(refs)})
            warnings.append(f"This Recipe used {len(refs)} reference image{'s' if len(refs) > 1 else ''} of yours. "
                            "Attach them again for the same result.")
        if vals.get("mask", "none").lower() != "none":
            reattach.append({"field": "mask", "label": "Painted area", "count": 1})
            warnings.append("This Recipe was an area edit. Paint the area again for the same result.")
    elif kind == "video":
        for key, label in IMAGE_SLOTS.items():
            if vals.get(key, "none").lower() != "none":
                reattach.append({"field": key, "label": label, "count": 1})
                warnings.append(f"This Recipe used your own {label.lower()}. Attach it again for the same result.")
    else:
        plan = {k: vals.get("plan." + k, "") for k in PLAN_KEYS}
        for k in ("start_frame", "final_frame", "motion"):
            if not plan[k].strip():
                recipe_fail(f"the {PLAN_LABELS[k]} is empty.")
        req["plan"] = plan

    # Elements are named, never carried: say which ones the Creator does not have
    texts = [req[k] for k in ("prompt", "who", "where", "what") if k in req]
    listed = [x.strip().lstrip("@") for x in vals.get("elements", "none").split(",")]
    names = recipe_elements(texts + [" ".join("@" + x for x in listed if x and x.lower() != "none")])
    have = {e["name"].lower() for e in elements}
    missing = [n for n in names if n.lower() not in have]
    for n in missing:
        warnings.append(f"@{n} is not one of your Elements. Add an Element named {n}, or the result will differ.")
    endpoint = {"image": "/api/image", "video": "/api/video", "director": "/api/director/render"}[kind]
    return {"version": RECIPE_VERSION, "kind": kind, "endpoint": endpoint, "request": req, "elements": names,
            "missing_elements": missing, "reattach": reattach, "warnings": warnings}

