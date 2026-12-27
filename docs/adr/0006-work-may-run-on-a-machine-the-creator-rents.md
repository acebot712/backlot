# A Job's work may run on a machine the Creator rents

Supersedes the "runs entirely on the Creator's machine" part of ADR 0001. The Creator decided this on 2026-12-27.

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

## The second step: what was decided

The Creator agreed to these on 2026-12-27.

- **What moves.** Only what ComfyUI runs: an image, an Edit, a Wan 2.2 or MiniMax H3 video. LTX-2.5, Extend, Add sound and the planner run on Apple's MLX and stay on this Mac. Replacing those off Apple chips is a later step with its own quality check.
- **One switch.** "This Mac" or "Rented machine", for everything, not a choice per Model or per Job. While it is on the rented machine, every Job ComfyUI runs goes there and the rest run here. Each Job keeps where it ran (`ran_on`).
- **Backlot starts and stops the machine.** Turning the switch starts it. A provider's adapter says only how its machine is turned on and off and where it is; the first adapter is for one provider.
- **The provider.** Google Cloud first, if its terms allow the Creator's pictures; otherwise another GPU provider. On 2026-12-27 its acceptable use policy was silent on legal adult content, where three GPU providers each had wording that could be read against it. None says yes in writing.
- **Reached through an SSH tunnel only.** The far ComfyUI listens on that machine's own localhost; nothing is open to the internet, and Backlot calls it at a 127.0.0.1 address. The folder it writes to is emptied after each Job and whenever the machine starts.
- **Model files** live on a disk that survives the machine being turned off, filled once by a setup script. Backlot asks the far ComfyUI what it has, and a Job for a Model it lacks fails by name before anything is sent.
- **Two guards on spending.** Backlot turns the machine off after 15 minutes with no call to it, and two minutes after the switch goes back to this Mac. The machine also turns itself off when nothing has called it for 30 minutes, which covers this Mac sleeping. The page shows that it is on and about what it has cost.
- **No silent fallback.** When the machine does not answer, the Job fails saying so. It never runs on this Mac instead: the far Model may not fit here, and a fallback would hide a machine that is still being paid for.

## What the second step's first part did

- `studio/places.py` holds the switch and the machine: the tunnel, what the far ComfyUI has, the idle stop, and the sentences for a machine that does not answer. `studio/comfy.py` sends each Job's work to this Mac's ComfyUI or the machine's, and the memory LTX-2.5 and the planner ask for is always this Mac's.
- `GET /api/kernel/place` says where work runs and what the machine has cost; `POST /api/place`, Backlot's own, sets it. With no machine set up the switch is refused and everything runs here, as before.
- `places_test.py` holds it to this with a stand-in machine: nothing is rented and no SSH is opened.
- No path in a Job's settings crosses to the machine. What still names a path (an Extend's source, a sound's source, a join's clips) belongs to kinds that stay on this Mac, and a picture ComfyUI starts from is uploaded to it. So names in place of those paths wait until those kinds move.

## What its second part did

The Creator agreed on 2026-12-27: Google Cloud, one A100 to begin with (the L4 is tried once a 720p clip has been measured), a 200 GB balanced disk, the model files copied up from this Mac over SSH so no token is put on the machine, the same region as the machine that trains a Character, and the Creator runs the setup himself under his own sign-in.

- A Google Cloud adapter in `studio/places.py` turns the machine on and off with the Creator's own `gcloud` and finds its address each time.
- `setup/rented_gcloud.sh` creates the machine, installs ComfyUI and the two add-ons at this Mac's versions on its localhost only, copies the model files, sets the machine's own 30 minute idle stop, writes `rented.json` and turns the machine off. It asks before creating anything.
- The engine light at the top of the page is the switch. It says where work runs, how long the machine has been on and about what that cost, and asks before switching either way.
- The page asking whether ComfyUI answers no longer counts as using the machine.

## Left

- The setup script, the tunnel and the machine's own idle stop have never run for real: nothing has been rented yet.
- A time estimate is still this Mac's, whichever place the work runs.
- The rule that unloads ComfyUI's models between different Models is this Mac's (48 GB, Apple silicon) and is applied to the machine too, where it only costs a reload.
- LTX-2.5, every Extend, Add sound and the planner run on Apple chips only.
