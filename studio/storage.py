"""Saving the Library's JSON files (jobs, Scenes, Elements) so a crash never leaves a half-written file."""
import threading
import uuid

save_lock = threading.Lock()  # the worker and request threads both save; take turns


def write_json(path, text, unique=True):
    """Write text to path through a temporary file next to it. unique: a fresh temporary name for every write."""
    with save_lock:
        tmp = path.with_name(f"{path.stem}.{uuid.uuid4().hex[:8]}.tmp" if unique else f"{path.stem}.tmp")
        tmp.write_text(text)
        tmp.replace(path)
