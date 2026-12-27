"""Backlot: one local page for FLUX 3 Klein images (via ComfyUI) and LTX-2.5 video (via ltx-2-mlx).

Start it with `backlot` (see backlot.py), which runs this file and serves http://127.0.0.1:8765. The server itself
lives in the studio package (see studio/__init__.py for its layers); this file only loads the saved state, starts the
worker and serves the API.
"""
import uvicorn

from studio import elements, films, jobs, library, pipeline, scenes
from studio.api import app
from studio.settings import PORT

if __name__ == "__main__":
    jobs.load_state()
    library.load_shelf()  # after the Jobs: the first time, their likes and Collections move to the Library's own file
    elements.load_elements()
    scenes.load_scenes()
    films.load_films()
    pipeline.start_worker()
    films.resume_all()
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
