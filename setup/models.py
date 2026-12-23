"""Getting the models: license access, Hugging Face sign-in and downloads, executing the plan's model steps.

install_models(plan, ...) runs, in order:
  accept_license  for each gated repo still lacking access: sign in with Hugging Face's own login if needed, print
                  the license page, open it in the browser, explain the click, then ask Hugging Face again every few
                  seconds until access works. Ctrl+C cancels (the caller turns KeyboardInterrupt into a plain message).
  use_cached      the file is already in the Hugging Face cache: hard-link it into model storage (same drive, no extra
                  space) or copy it (another drive). Nothing is downloaded.
  download        Hugging Face's own downloader (hf_hub_download into the model's folder), which resumes partial files
                  on the next run. Files already at their destination never reach this step (the plan skips them).
Each model shows its size, progress and time left. Only files listed in the manifest are ever fetched, so models
Backlot does not use (the FLUX base model, the prompt upsampler) never are.

The Hugging Face token is Hugging Face's business: signing in runs `hf auth login` from Backlot's environment, which
stores the token where Hugging Face's tools keep it, and downloads read it from there. Backlot never prints, logs,
passes or copies it; every line setup writes goes through redact() in case an error message carries it.

Injectable for tests: check_access(repo), download(repo, path, dest_dir, progress), sign_in(), open_page(url),
sleep(seconds), clock().
"""
import os
import re
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

from .plan import GRANTED, MISSING, NOT_SIGNED_IN, UNKNOWN, HubAccessChecker, gb, hub_token

POLL_SECONDS = 5           # how often to ask Hugging Face whether the license click went through
REMIND_EVERY = 12          # polls between "still waiting" lines (about a minute)
UNKNOWN_RETRIES = 3        # tries before "Hugging Face cannot be reached" stops setup
TOKEN_RE = re.compile(r"\bhf_[A-Za-z0-9]{6,}")


class Stop(Exception):
    """A model step that cannot go on: what it was doing, what went wrong, what to try."""

    def __init__(self, what, message, fix):
        super().__init__(message)
        self.what, self.message, self.fix = what, message, fix


def redact(text, tokens=()):
    """text with any Hugging Face token removed: the known token(s) and anything shaped like one."""
    text = str(text)
    for t in tokens:
        if t and len(t) >= 6:
            text = text.replace(t, "hf_***")
    return TOKEN_RE.sub("hf_***", text)


class Output:
    """Every line setup writes about models: to the terminal and to the log file, always redacted.
    Progress lines rewrite themselves in a terminal and are written every 10% otherwise; the log gets every 10%.
    The log file is only touched once there is model work or a failure (start_log), so a run with nothing to do
    changes nothing on disk."""

    def __init__(self, stream=None, log_path=None, tokens=None):
        self.stream = stream or sys.stdout
        self.log_path = Path(log_path) if log_path else None
        self.tokens = tokens if tokens is not None else (lambda: [hub_token()])
        self.tty = bool(getattr(self.stream, "isatty", lambda: False)())
        self._open_line = False
        self._pending, self._logging = [], False

    def _clean(self, text):
        return redact(text, self.tokens())

    def start_log(self):
        if self._logging or not self.log_path:
            return
        self._logging = True
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.log_path, "a") as f:
            f.write(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        for line in self._pending:
            self.log(line)
        self._pending = []

    def on_stream(self, stream, log=True):
        """Another Output writing to stream with the same token redaction. With log, it appends to this one's log file,
        which is started first if it has not been; without, it logs nothing."""
        other = Output(stream=stream, log_path=self.log_path if log else None, tokens=self.tokens)
        if log and self.log_path:
            self.start_log()
            other._logging = True  # the header is already written
        return other

    def log(self, text):
        """Write text to the log file only (held back until start_log)."""
        if not self.log_path:
            return
        if not self._logging:
            self._pending.append(text)
            return
        with open(self.log_path, "a") as f:
            f.write(text + "\n")

    def say(self, text=""):
        text = self._clean(text)
        if self._open_line:
            self.stream.write("\n")
            self._open_line = False
        self.stream.write(text + "\n")
        self.stream.flush()
        self.log(text)

    def progress(self, text, milestone):
        """A progress line: rewritten in place in a terminal; written (and logged) only at milestones otherwise."""
        text = self._clean(text)
        if self.tty:
            self.stream.write("\r" + text + "\x1b[K")
            self.stream.flush()
            self._open_line = True
        elif milestone:
            self.stream.write(text + "\n")
            self.stream.flush()
        if milestone:
            self.log(text)


def time_left(seconds):
    if seconds is None:
        return "working out time left"
    if seconds < 60:
        return "less than a minute left"
    minutes = round(seconds / 60)
    if minutes < 60:
        return f"about {minutes} min left"
    return f"about {minutes // 60} h {minutes % 60:02d} min left"


class ModelProgress:
    """Progress for one model across its files: bytes in place out of the model's size, speed and time left.
    Speed counts only bytes fetched in this run, so resumed bytes do not make the estimate look faster."""

    def __init__(self, out, total, done_before, clock, every=0.5):
        self.out, self.total, self.clock, self.every = out, total, clock, every
        self.base = done_before      # bytes of this model already in place before the current file
        self.start_done = done_before
        self.t0 = clock()
        self.last_draw = None
        self.last_tenth = int(done_before * 10 / total) if total else 10
        self.done = done_before

    def file_done(self, size):
        self.base += size
        self.update(0)

    def update(self, file_bytes):
        """file_bytes: how much of the current file is in place (resumed bytes included)."""
        self.done = min(self.base + file_bytes, self.total)
        now = self.clock()
        tenth = int(self.done * 10 / self.total) if self.total else 10
        milestone = tenth > self.last_tenth
        if not milestone and self.last_draw is not None and now - self.last_draw < self.every:
            return
        self.last_draw = now
        if milestone:
            self.last_tenth = tenth
        self.out.progress(self.line(now), milestone)

    def line(self, now=None):
        now = self.clock() if now is None else now
        pct = 100 * self.done / self.total if self.total else 100
        fetched, spent = self.done - self.start_done, now - self.t0
        left = None
        if self.done >= self.total:
            left_text = "done"
        else:
            if fetched > 0 and spent > 0:
                left = (self.total - self.done) / (fetched / spent)
            rate = f", {fetched / spent / 1e6:.0f} MB/s" if fetched > 0 and spent > 0 else ""
            left_text = time_left(left) + rate
        return f"    {gb(self.done)} of {gb(self.total)}  {pct:3.0f}%  {left_text}"


class _Bar:
    """Stands in for the tqdm progress bar huggingface_hub drives, forwarding the bytes to a callback.
    A Xet download can open two bars (bytes received, bytes written) for one file; the callback gets the larger."""

    def __init__(self, group, total=None, initial=0, **_):
        self.group, self.total, self.n = group, total, initial
        group.append(self)
        self._report()

    def _report(self):
        self.group.report(max(b.n for b in self.group))

    def update(self, n=1):
        self.n += n or 0
        self._report()

    def update_transfer(self, n=1):
        pass

    def set_description(self, *_, **__):
        pass

    def refresh(self, *_, **__):
        pass

    def reset(self, total=None):
        self.n = 0
        if total is not None:
            self.total = total

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _BarGroup(list):
    def __init__(self, report):
        super().__init__()
        self.report = report


class HubDownloader:
    """Downloads one file with Hugging Face's own downloader into dest_dir (hf_hub_download, local_dir mode).
    It reads the token from where Hugging Face's tools keep it; Backlot does not pass one. A partial file is kept in
    dest_dir/.cache/huggingface/download and the next run resumes from it."""

    def __call__(self, repo, path, dest_dir, progress):
        from huggingface_hub import hf_hub_download
        group = _BarGroup(progress)

        class Bar(_Bar):
            def __init__(self, *a, **kw):
                super().__init__(group, *a, **kw)

        return Path(hf_hub_download(repo_id=repo, filename=path, local_dir=str(dest_dir), tqdm_class=Bar))


def hf_command():
    """How to run Hugging Face's own command line from Backlot's environment."""
    script = Path(sys.executable).parent / "hf"
    return [str(script)] if script.exists() else [sys.executable, "-m", "huggingface_hub.cli.hf"]


def hub_sign_in():
    """Hugging Face's own login (`hf auth login`), talking straight to the terminal. Backlot sees none of it:
    the token goes from the Creator (or the browser) to Hugging Face's token file."""
    if not sys.stdin.isatty():
        raise Stop("signing in to Hugging Face", "Setup is not running in a terminal, so it cannot ask you to sign in.",
                   f"Sign in once with: {' '.join(hf_command())} auth login   then run setup again.")
    subprocess.run(hf_command() + ["auth", "login"], check=False)


def place_from_cache(source, dest, progress, chunk=64 * 2 ** 20):
    """Put a file from the Hugging Face cache at dest: a hard link on the same drive, else a copy (with progress)."""
    source = Path(source).resolve()  # snapshots/ holds links into blobs/
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".backlot-copy")
    tmp.unlink(missing_ok=True)
    try:
        os.link(source, tmp)
        progress(source.stat().st_size)
        how = "linked"
    except OSError:
        done = 0
        with open(source, "rb") as src, open(tmp, "wb") as out:
            while block := src.read(chunk):
                out.write(block)
                done += len(block)
                progress(done)
        shutil.copystat(source, tmp)
        how = "copied"
    tmp.replace(dest)
    return how


def _access_message(repo, state):
    return {MISSING: f"Hugging Face says your account has not accepted the license for {repo} yet.",
            NOT_SIGNED_IN: "You are not signed in to Hugging Face.",
            UNKNOWN: "Hugging Face cannot be reached right now."}.get(state, state)


class ModelInstaller:
    def __init__(self, plan, check_access=None, download=None, sign_in=None, open_page=None, sleep=None, clock=None,
                 out=None, poll_seconds=POLL_SECONDS):
        self.plan = plan
        self.check_access = check_access or HubAccessChecker()
        self.download = download or HubDownloader()
        self.sign_in = sign_in or hub_sign_in
        self.open_page = open_page or webbrowser.open
        self.sleep = sleep or time.sleep
        self.clock = clock or time.monotonic
        self.out = out or Output()
        self.poll = poll_seconds
        self.signed_in_here = False

    def say(self, text=""):
        self.out.say(text)

    # ---- licenses ------------------------------------------------------------------------------------------------

    def access(self, repo):
        state = self.check_access(repo)
        tries = 1
        while state == UNKNOWN and tries < UNKNOWN_RETRIES:
            self.sleep(self.poll)
            state, tries = self.check_access(repo), tries + 1
        if state == UNKNOWN:
            raise Stop("checking license access", f"Hugging Face could not be reached to check access to {repo}.",
                       "Check the internet connection and run setup again. Anything already downloaded is kept.")
        return state

    def do_sign_in(self, repo):
        if self.signed_in_here:
            raise Stop("signing in to Hugging Face", "Hugging Face still says you are not signed in.",
                       f"Run setup again and finish signing in, or sign in with: {' '.join(hf_command())} auth login")
        self.say("  Sign in to Hugging Face")
        self.say(f"    {repo} needs a free Hugging Face account: its makers ask everyone who downloads it to accept")
        self.say("    their license once, and Hugging Face records that against your account.")
        self.say("    Hugging Face's own sign-in starts now. It can open your browser, or take an access token you")
        self.say("    paste in (make one at https://huggingface.co/settings/tokens, type Read). Hugging Face keeps the")
        self.say("    token in its own settings folder; Backlot never sees, prints or stores it.")
        self.say()
        try:
            self.sign_in()  # its return value is ignored on purpose: whatever it hands back stays unread
        except Stop as e:  # nobody at a terminal: say everything a person has to do, once, so one visit covers it
            pages = "; ".join(dict.fromkeys(st.url for st in self.plan.steps if st.action == "accept_license" and st.url))
            raise Stop(e.what, e.message,
                       "This part needs a person, once. 1. Make a free account at https://huggingface.co/join if you have "
                       f'none. 2. Signed in there, open each license page and click "Agree and access repository": {pages}. '
                       f"3. Sign in on this Mac with: {' '.join(hf_command())} auth login   (or set HF_TOKEN to a Read "
                       "access token from https://huggingface.co/settings/tokens for this run). 4. Run setup again.") from None
        self.signed_in_here = True
        self.say()

    def ensure_access(self, step):
        repo, url = step.repo, step.url
        state = self.access(repo)
        if state == NOT_SIGNED_IN:
            self.do_sign_in(repo)
            state = self.access(repo)
            if state == NOT_SIGNED_IN:
                self.do_sign_in(repo)  # raises: one sign-in per run
        if state == GRANTED:
            self.say(f"  {repo}: license accepted")
            return
        self.say(f"  License for {repo}")
        self.say(f"    {_access_message(repo, state)}")
        self.say(f"    Page: {url}")
        self.say("    Opening it in your browser now. On that page:")
        self.say("      1. Sign in to Hugging Face if it asks (the same account as here).")
        self.say('      2. Read the license, then click "Agree and access repository".')
        self.say("    Setup checks every few seconds and carries on by itself once Hugging Face says yes.")
        self.say("    To stop instead, press Ctrl+C. Nothing is lost: run setup again to pick up here.")
        try:
            self.open_page(url)
        except Exception:
            self.say("    (Could not open the browser: copy the page address above into it.)")
        polls = 0
        while True:
            self.sleep(self.poll)
            polls += 1
            state = self.check_access(repo)
            if state == GRANTED:
                self.say(f"    Access granted for {repo}.")
                return
            if state == NOT_SIGNED_IN:
                self.do_sign_in(repo)
            elif polls % REMIND_EVERY == 0:
                why = "still offline, trying again" if state == UNKNOWN else "not accepted yet"
                self.say(f'    Still waiting ({why}). Click "Agree and access repository" on {url}, or press Ctrl+C.')

    # ---- files ---------------------------------------------------------------------------------------------------

    def fetch_model(self, mc, steps):
        m = mc.model
        before = sum(f.size for f in mc.files if f.state == "present")
        before += sum(f.have_bytes for f in mc.files if f.state == "partial")
        cached = [s for s in steps if s.action == "use_cached"]
        fetching = sum(s.bytes for s in steps if s.action == "download")
        parts = []
        if fetching:
            resumed = sum(f.have_bytes for f in mc.files if f.state == "partial")
            parts.append(f"{gb(fetching)} to download" + (f", resuming after {gb(resumed)}" if resumed else ""))
        if cached:
            parts.append(f"{len(cached)} file{'s' if len(cached) > 1 else ''} from the Hugging Face cache")
        self.say(f"  {m.name}  {gb(m.size)}  ({'; '.join(parts)})")
        progress = ModelProgress(self.out, m.size, before, self.clock)
        checks = {f.path: f for f in mc.files}
        for s in steps:
            fc = checks[s.file]
            progress.base -= fc.have_bytes if fc.state == "partial" else 0
            if s.action == "use_cached":
                how = place_from_cache(s.source, s.dest, progress.update)
                self.out.log(f"    {s.file}: {how} from {s.source}")
                progress.start_done += fc.size  # placed, not fetched: keep it out of the speed
            else:
                self.fetch_file(m, s, progress)
            if not s.dest.is_file() or s.dest.stat().st_size != fc.size:
                got = s.dest.stat().st_size if s.dest.is_file() else 0
                raise Stop(f"downloading {m.name}", f"{s.file} came out at {got} bytes; Backlot expects {fc.size}.",
                           "Run setup again. If it happens again, Hugging Face may have changed the file: report it.")
            progress.file_done(fc.size)
        self.say(progress.line())

    def fetch_file(self, m, s, progress):
        try:
            self.download(s.repo, s.file, self._local_dir(s), progress.update)
        except KeyboardInterrupt:
            raise
        except Exception as e:
            kind = type(e).__name__
            gated = "401" in str(e) or "403" in str(e) or kind in ("GatedRepoError", "RepositoryNotFoundError")
            fix = ("Check that you are signed in to Hugging Face and accepted the license, then run setup again."
                   if gated else
                   "Check the internet connection and free disk, then run setup again: it resumes where it stopped.")
            raise Stop(f"downloading {m.name}", f"{s.file} did not finish: {kind}: {e}", fix) from None

    @staticmethod
    def _local_dir(s):
        """The folder hf_hub_download writes into, so that folder/<repo path> is the step's destination."""
        return Path(str(s.dest)[: -len(s.file)]) if str(s.dest).endswith(s.file) else s.dest.parent

    # ---- all of it -----------------------------------------------------------------------------------------------

    def run(self):
        """Execute the plan's model steps. Returns the ids of the models fetched or placed."""
        licenses = [s for s in self.plan.steps if s.action == "accept_license"]
        files = [s for s in self.plan.steps if s.action in ("use_cached", "download")]
        if licenses or files:
            self.out.start_log()
        if licenses:
            self.say("Licenses")
            for s in licenses:
                self.ensure_access(s)
            self.say()
        self.say(f"Models (stored in {self.plan.models_dir})")
        done = []
        for mc in self.plan.models:
            steps = [s for s in files if s.model == mc.model.id]
            if not steps:
                self.say(f"  {mc.model.name}  {gb(mc.model.size)}  already here")
                continue
            self.fetch_model(mc, steps)
            done.append(mc.model.id)
        return done


def install_models(plan, **kw):
    return ModelInstaller(plan, **kw).run()
