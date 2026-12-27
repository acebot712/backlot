"""Only this Mac's own page and its own programs may use the server. Backlot has no accounts, so anything that reaches
it can make, read and delete the Library; the server listens on 127.0.0.1 only, but a web page open in the Creator's
browser can still send requests to 127.0.0.1. Two checks on every request keep such a page out:

- the Host header names this server (127.0.0.1, localhost or [::1], on its port). A page that points its own domain name
  at 127.0.0.1 (DNS rebinding) sends its own name here, and is refused.
- a browser's Origin and Sec-Fetch-Site headers, when sent, say the request comes from Backlot's own page. Following a
  link to Backlot from another site is allowed: that only opens the page.

A script, curl or the backlot command sends none of the browser headers and the right Host, so it is let through.
BACKLOT_ALLOWED_HOSTS adds names, comma separated, for a Creator who reaches Backlot another way on purpose (a
forwarded port, a reverse proxy): "studio.lan:8765,studio.lan".

The check joins the Kernel's app (kernel_api.py), which Backlot's own routes are added to: api.py imports this module
last, and so does a server of the Kernel alone.
"""
import os

from fastapi.responses import JSONResponse

from .kernel_api import app
from .settings import PORT

LOCAL_NAMES = ("127.0.0.1", "localhost", "[::1]")
REFUSAL = "Backlot only answers its own page and programs on this Mac. This request came from somewhere else."


def allowed_hosts(port=PORT, extra=None):
    extra = os.environ.get("BACKLOT_ALLOWED_HOSTS", "") if extra is None else extra
    return {f"{n}:{port}" for n in LOCAL_NAMES} | {h.strip().lower() for h in extra.split(",") if h.strip()}


def refused(method, headers, hosts):
    """Why this request is refused, or None. headers: lower-case names to values."""
    host = (headers.get("host") or "").lower()
    if host not in hosts:
        return f"host {host or '(none)'}"
    origin = headers.get("origin")
    if origin is not None and origin.lower() not in {f"http://{h}" for h in hosts} | {f"https://{h}" for h in hosts}:
        return f"origin {origin}"
    site = headers.get("sec-fetch-site")
    if site in ("cross-site", "same-site") and not (method == "GET" and headers.get("sec-fetch-mode") == "navigate"):
        return f"a {site} request"
    return None


@app.middleware("http")
async def own_page_only(request, call_next):
    why = refused(request.method, {k.lower(): v for k, v in request.headers.items()}, allowed_hosts())
    if why:
        return JSONResponse({"detail": REFUSAL, "reason": why}, status_code=403)
    return await call_next(request)
