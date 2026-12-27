# A Job's work may run on a machine the Creator rents

Supersedes the "runs entirely on the Creator's machine" part of ADR 0001. The Creator decided this on 2026-12-28.

A Job's work may now run on a machine the Creator rents and controls, running the same open Models, as well as on this Mac. Two things forced it: a 9 second clip at 720p does not fit in this Mac's 48 GB (it thrashed for 90 minutes and was cancelled), and training a model of a Character cannot run here at all. The Creator wants the choice between this Mac and a rented machine to be as simple as a toggle.

What stays from ADR 0001: no hosted model services from other companies, no accounts, credits or plans, and no sharing or publishing features. A rented machine is the Creator's own computer for the time it is rented: it runs the same Models and add-ons Backlot runs here. We chose this over allowing any hosted model service because it solves both problems while the Creator's prompts and pictures stay on machines the Creator controls.

## What must hold wherever the work runs

- The queue, the Job list, the Library and both Apps stay on this Mac. Only a Job's work goes elsewhere, and what it made comes home.
- The adults-only rule is made on this Mac, where a Job is queued (`models.keep_adult` in `jobs.enqueue`), on the words as they will reach the Model. A far machine is never trusted to make that check, and no setting of where work runs can skip it.
- Nothing is sent to a far machine that the Job does not need: its words, its settings and the pictures it starts from.

## The steps

1. One module owns everything Backlot says to ComfyUI (`studio/comfy.py`): start it, hand it a picture, run a graph and follow it, stop it, ask it to unload, and bring home what it made. What it made is fetched over HTTP, also on this Mac, so there is one path and ComfyUI's address is the only fact about where it is. A `comfyui_url` setting names a ComfyUI Backlot does not start; left empty, Backlot starts its own as before.
2. A second place behind the runner seam: whether a Model can run there, how long it takes there, how to stop it, and names in place of paths in a Job's settings, then an adapter that runs a Job's work on another machine and brings the file home.

## What the first step did

- ComfyUI no longer writes into the Library. The one Backlot starts writes to a folder of its own in Backlot's state (`.comfyui/output`); Backlot fetches each file, saves it under a name of its own (`studio_<date>_<time>_<job>.png`), and clears ComfyUI's copy. Pictures made before keep their old names.
- `comfy_test.py` holds the module to this against a small ComfyUI of the test's own, which keeps its files in memory and can be told to fail: a dropped connection, a finished graph with no file, a file that cannot be fetched or comes back empty, a cancel mid-run.

## Left for the second step

- Which Models and add-ons are there is still read from this Mac's disk, so `comfyui_url` is only useful for a ComfyUI that shares this Mac's model storage.
- A ComfyUI Backlot did not start keeps its own copy of each file it made: there is no call to clear it.
- The rule that unloads ComfyUI's models between different Models is this Mac's (48 GB, Apple silicon) and still applies to any address.
- LTX-2.5, every Extend and the planner run on Apple chips only.
- How a rented machine is reached, secured, paid for and shut down is not decided.
