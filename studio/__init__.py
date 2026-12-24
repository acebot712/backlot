"""Backlot's server, split by concern. server.py is the entry point; the layers, lowest first:

settings, errors, storage, media      where things live and small file helpers
looks, elements, presets               the Looks, Elements, Presets, sizes and the prompt that actually runs
models                                 the Models: what each can do, whether it is on this Mac, what a Job loads
estimates                              how long a Job is expected to take: the one place a time is worked out
jobs                                   the Job store, queue and worker loop
flux, wan, ltx, llm, assembly,         runners (real ones, and the test-mode stand-ins); flux also holds the
standins                               ComfyUI calls that wan shares
runners                                which runner each Job type uses, and what says which Models are here, chosen once
director, extend, edits, library,      domain: Director, Extend, Edits, the Library, Scenes, Recipes, Films, and
scenes, recipes, films, generations    making the images and videos the Creator asks for (generations)
nextsteps                              what can be done with a finished Generation, asked of the modules above
pipeline                               the worker's runner table, what happens after a Job, Cancel and Quit
schemas                                the shape of each request the API takes
api                                    the FastAPI app and its routes, which parse a request and call the domain
"""
