"""The install plan: every check and decision setup makes, as data, before anything is downloaded.

build_plan() looks at machine facts, the chosen profile, model storage, the Hugging Face cache and license
access, and returns a Plan. It only reads. setup/models.py executes plan.steps in order:
  accept_license  open step.url, explain the click, wait until access is granted
  use_cached      the file is already in the Hugging Face cache; put it at step.dest without downloading
  download        fetch step.file from step.repo to step.dest (step.bytes still to fetch; partial files resume)
Before any of those, plan.tools lists the tool steps (setup/tools.py: uv, ffmpeg, the Python environments, ComfyUI,
the LTX runner), each with what, where, why, how setup tells it is done, and whether it is.
render() turns a Plan into the text the Creator reads.
"""
import base64
import hashlib
import json
import os
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import machine, manifest

# license access states
OPEN = "open"                # not gated
NOT_NEEDED = "not_needed"    # gated, but every file is already here, so nothing to download
GRANTED = "granted"
MISSING = "missing"          # signed in, license not accepted yet
NOT_SIGNED_IN = "not_signed_in"
UNKNOWN = "unknown"          # could not check (offline, Hugging Face unreachable)
NEEDS_ACTION = (MISSING, NOT_SIGNED_IN, UNKNOWN)


@dataclass
class FileCheck:
    path: str
    size: int
    dest: Path
    state: str                    # present | in_cache | partial | missing
    found_at: Path | None = None  # where the full file already is (dest or the Hugging Face cache)
    have_bytes: int = 0           # bytes already fetched for a partial file (at dest, or Hugging Face's partial file)

    @property
    def download_bytes(self):
        return 0 if self.state in ("present", "in_cache") else self.size - self.have_bytes


@dataclass
class ModelCheck:
    model: manifest.Model
    dest: Path
    files: list
    access: str = OPEN

    @property
    def state(self):
        if all(f.state in ("present", "in_cache") for f in self.files):
            return "present"
        if any(f.state != "missing" for f in self.files):
            return "partial"
        return "missing"

    @property
    def download_bytes(self):
        return sum(f.download_bytes for f in self.files)


@dataclass
class Step:
    action: str        # accept_license | use_cached | download
    model: str = ""    # manifest model id ("" for a license step, which covers a whole repo)
    repo: str = ""
    file: str = ""
    source: Path | None = None
    dest: Path | None = None
    bytes: int = 0
    url: str = ""


@dataclass
class Plan:
    machine: machine.MachineFacts
    supported: bool
    problem: str | None
    recommended: str | None
    profile: str | None
    models_dir: Path
    models: list = field(default_factory=list)
    licenses_needed: list = field(default_factory=list)  # one ModelCheck per gated repo still needing access
    warnings: list = field(default_factory=list)
    steps: list = field(default_factory=list)
    tools: list = field(default_factory=list)  # tools.ToolCheck per tool step, in install order

    @property
    def tools_download_bytes(self):
        return sum(t.download_bytes for t in self.tools if not t.done)

    @property
    def extra_bytes(self):
        """Room the tool steps need beyond their downloads (unpacked environments, uv's cache)."""
        return sum(max(t.disk_bytes - t.download_bytes, 0) for t in self.tools if not t.done)

    @property
    def download_bytes(self):
        return sum(m.download_bytes for m in self.models) + self.tools_download_bytes

    @property
    def disk_needed_bytes(self):
        return self.download_bytes + self.extra_bytes

    @property
    def disk_short(self):
        return self.supported and self.disk_needed_bytes > self.machine.free_bytes

    @property
    def ready(self):
        """True when nothing would stop the install (licenses are handled during it)."""
        return self.supported and not self.disk_short

    def model(self, model_id):
        return next(m for m in self.models if m.model.id == model_id)

    def to_dict(self):
        def model_dict(m):
            return {"id": m.model.id, "name": m.model.name, "repo": m.model.repo, "gated": m.model.gated,
                    "license_url": m.model.license_url, "dest": m.dest, "size_bytes": m.model.size, "state": m.state,
                    "download_bytes": m.download_bytes, "access": m.access,
                    "files": [{"path": f.path, "size_bytes": f.size, "dest": f.dest, "state": f.state, "found_at": f.found_at,
                               "download_bytes": f.download_bytes} for f in m.files]}
        d = {"machine": asdict(self.machine), "supported": self.supported, "problem": self.problem,
             "recommended": self.recommended, "profile": self.profile, "models_dir": self.models_dir,
             "models": [model_dict(m) for m in self.models],
             "licenses_needed": [{"repo": m.model.repo, "access": m.access, "license_url": m.model.license_url}
                                 for m in self.licenses_needed],
             "download_bytes": self.download_bytes, "disk_needed_bytes": self.disk_needed_bytes,
             "disk_free_bytes": self.machine.free_bytes, "disk_short": self.disk_short, "warnings": self.warnings,
             "steps": [asdict(s) for s in self.steps], "tools": [t.to_dict() for t in self.tools]}
        return json.loads(json.dumps(d, default=str))


def recommend(facts):
    """The profile this machine should install, or None when it cannot run v1 at all."""
    if machine.support_problem(facts):
        return None
    return "full" if facts.memory_gb >= manifest.FULL_MIN_MEMORY_GB else "images"


def hf_home():
    """Hugging Face's own settings folder (HF_HOME, else ~/.cache/huggingface)."""
    return Path(os.environ.get("HF_HOME") or Path.home() / ".cache" / "huggingface").expanduser()


def default_hf_cache():
    """Where Hugging Face's own tools keep downloads, following their environment variables."""
    if os.environ.get("HF_HUB_CACHE"):
        return Path(os.environ["HF_HUB_CACHE"]).expanduser()
    return hf_home() / "hub"


def hub_token():
    """The Hugging Face token from where Hugging Face's own tools keep it, or None. Callers only send it to Hugging
    Face or use it to redact output; it is never printed, logged or copied."""
    for var in ("HF_TOKEN", "HUGGING_FACE_HUB_TOKEN"):
        if os.environ.get(var):
            return os.environ[var].strip()
    for p in (os.environ.get("HF_TOKEN_PATH"), hf_home() / "token"):
        if p and Path(p).is_file():
            t = Path(p).read_text().strip()
            if t:
                return t
    return None


def _find_in_cache(cache, repo, path, size):
    """A complete copy of repo/path in the Hugging Face cache, or None. The main revision is tried first."""
    root = Path(cache) / ("models--" + repo.replace("/", "--"))
    snaps = root / "snapshots"
    if not snaps.is_dir():
        return None
    order = []
    ref = root / "refs" / "main"
    if ref.is_file():
        order.append(snaps / ref.read_text().strip())
    order += sorted(p for p in snaps.iterdir() if p not in order)
    for snap in order:
        f = snap / path
        if f.is_file() and f.stat().st_size == size:
            return f
    return None


def _short_hash(name):
    return base64.urlsafe_b64encode(hashlib.sha1(name.encode()).digest()).decode()


def hub_partial(dest_dir, path):
    """The partial file Hugging Face's downloader keeps while fetching path into dest_dir, or None.

    hf_hub_download(local_dir=dest_dir) writes to dest_dir/.cache/huggingface/download/<folders of path>/
    <hash>.<etag>.incomplete and resumes from it on the next run. This mirrors that layout (huggingface_hub's
    _local_folder.get_local_download_paths, which cannot be called here because it creates folders)."""
    parts = path.split("/")
    folder = Path(dest_dir, ".cache", "huggingface", "download", *parts[:-1])
    if not folder.is_dir():
        return None
    found = [f for f in folder.glob(_short_hash(parts[-1] + ".metadata") + ".*.incomplete") if f.is_file()]
    return max(found, key=lambda f: f.stat().st_size) if found else None


def check_file(mf, dest_dir, repo, cache):
    dest = Path(dest_dir) / mf.path
    have = dest.stat().st_size if dest.is_file() else 0
    if have != mf.size:
        part = hub_partial(dest_dir, mf.path)
        if part and part.stat().st_size < mf.size:
            have = max(0 if have > mf.size else have, part.stat().st_size)
    if have == mf.size:
        return FileCheck(mf.path, mf.size, dest, "present", dest, have)
    cached = _find_in_cache(cache, repo, mf.path, mf.size) if cache else None
    if cached:
        return FileCheck(mf.path, mf.size, dest, "in_cache", cached)
    if 0 < have < mf.size:
        return FileCheck(mf.path, mf.size, dest, "partial", None, have)
    return FileCheck(mf.path, mf.size, dest, "missing")  # absent, or a wrong-sized file that will be replaced


def model_dest(model, models_dir, locations=None):
    if locations and model.config_key and model.config_key in locations:
        return Path(locations[model.config_key])
    return Path(models_dir) / model.dest


def build_plan(facts, models_dir, profile=None, hf_cache=None, check_access=None, locations=None, tools=None):
    """Work out the install plan. Reads only: nothing is created, downloaded or changed.

    check_access(repo) -> granted | missing | not_signed_in | unknown is asked once per gated repo that still has
    something to download. locations: config keys (ltx_model, planner_model) that place a model outside models_dir.
    tools: the tool steps from tools.check_tools(), listed in the plan and counted in the download and disk totals."""
    models_dir = Path(models_dir)
    problem = machine.support_problem(facts)
    recommended = recommend(facts)
    plan = Plan(machine=facts, supported=problem is None, problem=problem, recommended=recommended,
                profile=None if problem else (profile or recommended), models_dir=models_dir)
    if problem:
        return plan
    plan.tools = list(tools or [])
    plan.warnings += machine.warnings(facts)
    if plan.profile == "full" and facts.memory_gb < manifest.FULL_MIN_MEMORY_GB:
        plan.warnings.append(f"This Mac has {facts.memory_gb} GB of memory. Video and Director need "
                             f"{manifest.FULL_MIN_MEMORY_GB} GB or more, so the full profile will likely not run here.")
    cache = default_hf_cache() if hf_cache is None else hf_cache
    asked = {}
    for model in manifest.profile_models(plan.profile):
        dest = model_dest(model, models_dir, locations)
        mc = ModelCheck(model, dest, [check_file(f, dest, model.repo, cache) for f in model.files])
        if model.gated:
            if mc.state == "present":
                mc.access = NOT_NEEDED
            else:
                if model.repo not in asked:
                    asked[model.repo] = check_access(model.repo) if check_access else UNKNOWN
                mc.access = asked[model.repo]
        plan.models.append(mc)
    seen = set()
    for mc in plan.models:
        if mc.access in NEEDS_ACTION and mc.model.repo not in seen:
            seen.add(mc.model.repo)
            plan.licenses_needed.append(mc)
            plan.steps.append(Step("accept_license", repo=mc.model.repo, url=mc.model.license_url))
    for mc in plan.models:
        for f in mc.files:
            if f.state == "in_cache":
                plan.steps.append(Step("use_cached", mc.model.id, mc.model.repo, f.path, f.found_at, f.dest))
            elif f.state in ("missing", "partial"):
                plan.steps.append(Step("download", mc.model.id, mc.model.repo, f.path, None, f.dest, f.download_bytes))
    return plan


class HubAccessChecker:
    """Asks Hugging Face whether the signed-in account may download a gated repo. Metadata only: no files are fetched.

    The token is read from where Hugging Face's own tools keep it and is only ever sent to Hugging Face in the
    request header; it is never printed, logged or copied."""

    def __init__(self, endpoint=None, timeout=10):
        self.endpoint = (endpoint or os.environ.get("HF_ENDPOINT") or "https://huggingface.co").rstrip("/")
        self.timeout = timeout

    def __call__(self, repo):
        token = hub_token()
        headers = {"User-Agent": "backlot-setup"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(f"{self.endpoint}/api/models/{repo}/auth-check", headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout):
                return GRANTED
        except urllib.error.HTTPError as e:
            if e.code == 401:
                return NOT_SIGNED_IN
            if e.code == 403:
                return MISSING if token else NOT_SIGNED_IN
            return UNKNOWN
        except (urllib.error.URLError, OSError, TimeoutError):
            return UNKNOWN


def gb(n):
    return f"{n / 1e9:.2f} GB" if 0 < n < 1e9 else f"{n / 1e9:.1f} GB"


_ACCESS_TEXT = {
    MISSING: "license not accepted yet",
    NOT_SIGNED_IN: "sign in to Hugging Face first",
    UNKNOWN: "access not checked: offline or Hugging Face unreachable",
}


JOIN_URL = "https://huggingface.co/join"


def summary(plan):
    """What a real install is about to do, in a few lines: shown before anything is downloaded (render() is the long
    form, for --dry-run). Says what is fetched, the room it needs, and the account the model licenses ask for."""
    f = plan.machine
    models = sum(m.download_bytes for m in plan.models)
    out = [f"Backlot will install the {plan.profile} profile: {manifest.PROFILE_SUMMARY[plan.profile]}.",
           f"  Download     {gb(plan.download_bytes)} (models {gb(models)}, tools {gb(plan.tools_download_bytes)})",
           f"  Disk needed  {gb(plan.disk_needed_bytes)} of {gb(f.free_bytes)} free",
           f"  Models go    {plan.models_dir}"]
    if plan.licenses_needed:
        n = len({m.model.repo for m in plan.licenses_needed})
        out.append(f"  Account      a free Hugging Face account, to accept {n} model license{'s' if n != 1 else ''}. Setup walks you")
        out.append(f"               through it after the tools. No account yet? Make one now at {JOIN_URL}")
    else:
        out.append("  Account      none needed: the model licenses are already accepted, or the models are here")
    if plan.download_bytes == 0:
        out.append("  Everything is already downloaded; setup only checks it.")
    return "\n".join(out)


def render(plan, dry_run=True):
    f = plan.machine
    head = "Backlot setup. Dry run: setup downloads and changes nothing." if dry_run else "Backlot setup."
    out = [head, "", "This Mac",
           f"  Chip       {machine.describe_chip(f)}",
           f"  Memory     {f.memory_gb} GB",
           f"  System     {machine.describe_os(f)}",
           f"  Free disk  {gb(f.free_bytes)} (at {f.disk_path})", ""]
    if not plan.supported:
        out += [plan.problem, ""]
        return "\n".join(out)
    summary = manifest.PROFILE_SUMMARY[plan.profile]
    if plan.profile == plan.recommended:
        out.append(f"Profile: {plan.profile} ({summary}), recommended for {f.memory_gb} GB")
    else:
        out.append(f"Profile: {plan.profile} ({summary}), your choice; recommended for {f.memory_gb} GB is {plan.recommended}")
    if plan.tools:
        out += ["", "Tools (inside Backlot's folder, or where config.json points)"]
        width = max(len(t.what) for t in plan.tools) + 2
        for t in plan.tools:
            status = "installed" if t.done else f"to install, about {gb(t.download_bytes)} to download"
            out.append(f"  {t.what:<{width}}{status}")
            out.append(f"    where  {t.where}")
            out.append(f"    why    {t.why}")
            out.append(f"    done   when {t.check}")
    out += ["", f"Models (stored in {plan.models_dir})"]
    width = max(len(m.model.name) for m in plan.models) + 2
    for m in plan.models:
        status = m.state
        if m.state == "present" and any(x.state == "in_cache" for x in m.files):
            status = "present (in the Hugging Face cache, no download)"
        elif m.state == "partial":
            status = f"partial, {gb(m.download_bytes)} left"
        out.append(f"  {m.model.name:<{width}}{gb(m.model.size):>9}  {status}")
    out.append("")
    if plan.licenses_needed:
        out.append("Licenses to accept")
        if any(m.access == NOT_SIGNED_IN for m in plan.licenses_needed):
            out.append("  Setup will ask you to sign in to Hugging Face once (the gated models need an account).")
        out.append('  Open each page and click "Agree and access repository":')
        for m in plan.licenses_needed:
            out.append(f"  {m.model.repo}  {m.model.license_url}  ({_ACCESS_TEXT[m.access]})")
    elif any(m.model.gated for m in plan.models):
        out.append("Licenses: all accepted, or not needed for what is already here")
    out += ["", f"Download     {gb(plan.download_bytes)}",
            f"Disk needed  {gb(plan.disk_needed_bytes)} of {gb(f.free_bytes)} free"]
    if plan.disk_short:
        short = plan.disk_needed_bytes - f.free_bytes
        out += ["", f"WARNING: not enough free disk. Setup needs {gb(plan.disk_needed_bytes)} but {f.disk_path} has "
                    f"{gb(f.free_bytes)} free. Free up {gb(short)}, or keep the models elsewhere (for example an external "
                    "drive) with --models-dir."]
    if plan.warnings:
        out += [""] + [f"Note: {w}" for w in plan.warnings]
    out.append("")
    return "\n".join(out)
