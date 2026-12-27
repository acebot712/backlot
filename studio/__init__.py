"""Backlot's server, split by concern. server.py is the entry point.

The Kernel (ADR 0005) runs Models and keeps the queue. It loads without any of Backlot's own features, and
kernel_alone_test.py holds it to that. Lowest first:

settings, errors, storage, media      where things live and small file helpers
kinds                                  the kinds of Job the worker runs: the Kernel's five, and any an App adds
models                                 the Models: what each can do, whether it is on this Mac, what a Job loads
estimates                              how long a Job is expected to take: the one place a time is worked out
jobs                                   the Job store, queue and worker loop; says when a Job is queued and when it ends
pictures                               how a request names a picture it starts from, and which file that is
flux, wan, ltx, h3, assembly, mix,     runners (real ones, and the test-mode stand-ins); flux also holds the
sound, standins                        ComfyUI calls that wan shares
runners                                which runner each of the Kernel's kinds uses, and what says which Models are here
extend, sound                          checking an Extend or an Add sound against its source
llm                                    asking the planner a question
kernel                                 the Kernel's start: its five kinds, the worker, Quit
submit                                 the Kernel's way in for an image or a video: a request used exactly as written
kernel_schemas, kernel_api, guard      the Kernel's own routes, all under /api/kernel/, and who may reach the server

Backlot's own App is built on it:

looks, elements, presets               the Looks, Elements, Presets, sizes and the prompt that actually runs (the
                                       Kernel still reads sizes from presets, and the Looks a Model draws: step 5)
director, director_time, outline,      the kinds it adds: a Director Shot and its Plan, a Film's Outline, an Improve
enhance
edits, library, scenes, recipes,       its features: Edits, the Library, Scenes, Recipes, Films, and making the
films, generations                     images and videos the Creator asks for (generations)
nextsteps                              what can be done with a finished Generation, asked of the modules above
pipeline                               the App joins the Kernel: adds its kinds, loads what listens for a Job ending

schemas                                the shape of each request Backlot's own routes take
api, guide                             Backlot's own routes and the page, added to the Kernel's app. They answer its own
                                       page; an App is sent to the Kernel's (an Edit is still shared: ADR 0005)
"""
