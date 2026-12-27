"""Backlot: one local page for FLUX 3 Klein images (via ComfyUI) and LTX-2.5 video (via ltx-2-mlx).

Start it with `backlot` (see backlot.py), which runs this file and serves http://127.0.0.1:8765. The server itself
lives in the studio package (see studio/__init__.py for its layers); this file only loads the saved state, starts the
worker and serves the API.

    server.py            Backlot: the Kernel and Backlot's own App on it (its page, Library, Films and the rest)
    server.py --kernel   the Kernel alone: only the routes under /api/kernel/, with none of Backlot's own App loaded.
                         What another App needs, and the check that the Kernel stands by itself (ADR 0005).
"""
import sys

import uvicorn

from studio.settings import PORT


def kernel_alone():
    from studio import guard, jobs, kernel  # noqa: F401 (guard: only this Mac's own programs may ask)
    from studio.kernel_api import app
    jobs.load_state()
    kernel.start_worker()
    return app


def backlot():
    from studio import elements, films, jobs, library, pipeline, scenes
    from studio.api import app
    jobs.load_state()
    library.load_shelf()  # after the Jobs: the first time, their likes and Collections move to the Library's own file
    elements.load_elements()
    scenes.load_scenes()
    films.load_films()
    pipeline.start_worker()
    films.resume_all()
    return app


if __name__ == "__main__":
    uvicorn.run(kernel_alone() if "--kernel" in sys.argv[1:] else backlot(), host="127.0.0.1", port=PORT, log_level="warning",
                timeout_graceful_shutdown=3)  # an App's open stream of events (GET /api/kernel/events) must not keep Backlot from stopping
