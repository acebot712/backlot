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

## Nothing is kept running there

The Creator said on 2026-12-27: running everything on his own Mac is still the core of Backlot. The rented machine is an extra for when the Mac is too slow or too short of memory and he is in a hurry, and he does not want anything kept running there at all.

So the machine is temporary. The first design of this part, a machine that is kept and turned off between uses, was dropped before it ever ran: its disk would have cost about $20 a month while idle.

- **A machine exists only while it is used.** It is created when the Creator switches to it and deleted, disk and all, when Backlot is done with it: after 15 minutes with no call, two minutes after the switch goes back to this Mac, or when Backlot stops. A machine that turned itself off is deleted, never started again.
- **One thing stays at Google Cloud: a storage bucket with the model files**, closed to the public. It is what lets a new machine be ready in minutes where copying 116 GiB up from this Mac takes hours. No picture and no prompt is ever put there. It is the only standing cost, a few dollars a month, and removing it is one command.
- **Model files go to the machine Job by Job.** A new machine has none. Before a Job runs, the files its Model loads are copied from the bucket to the machine, so a start does not wait for Models that will not be used.
- **ComfyUI is built once.** The first machine installs it and the two add-ons at this Mac's versions and keeps the result as one file in the bucket; every later machine unpacks that.
- **Three guards.** Backlot's own (above); the machine turns itself off after 30 minutes with nothing connected; and Google Cloud deletes it after 8 hours whatever happens.

What was built: a Google Cloud adapter in `studio/places.py` that creates and deletes the machine with the Creator's own `gcloud`; `setup/rented_boot.sh`, which each new machine runs as it starts; `setup/rented_gcloud.sh`, which the Creator runs once, makes the bucket, fills it from this Mac and creates no machine; and the engine light at the top of the page, which is the switch and says how long a machine has existed and about what it cost. The page asking whether ComfyUI answers does not count as using the machine.

Chosen with the Creator the same day: Google Cloud, one A100 to begin with (the L4 is tried once a 720p clip has been measured), the zone where the machine that trains a Character found one, and the Creator runs the setup himself under his own sign-in.

## Left

- None of this has run for real: the setup script, creating a machine, its boot script, the tunnel, copying a Model to it and the machine's own idle stop are all unproven. Nothing has been rented yet.
- A start takes some minutes, which has not been measured.
- A time estimate is still this Mac's, whichever place the work runs.
- The rule that unloads ComfyUI's models between different Models is this Mac's (48 GB, Apple silicon) and is applied to the machine too, where it only costs a reload.
- LTX-2.5, every Extend, Add sound and the planner run on Apple chips only.

## Filling the bucket (2026-12-27)

The Creator asked that setting up cost little time, since time spent setting up produces nothing. The bucket was to be filled by copying every model file from this Mac, about 150 GB over a home connection. It is now filled from two sides: a file with a public source that needs no login (`setup/sources.py`, each checked by its size against the copy here) is fetched inside Google Cloud by a small helper machine with no graphics card, which exists for those minutes and deletes itself; the rest is copied from this Mac. That is about 54 GB fetched and about 98 GB copied: the fine-tunes from Civitai and FLUX Klein's own files, which are most of the bulk, have no source a machine can fetch without the Creator's logins. Naming the Models wanted (`BACKLOT_ONLY`) cuts it further: FinePorn and DaSiWa alone are about 10 GB fetched and 53 GB copied. Filling the bucket rents no graphics machine. Not yet run.

## A Job may say where it runs, and the rented machine has a lane of its own (2026-12-27)

This changes "one switch for everything" above. The Creator wanted a long Film to run on the rented machine while his nightly Jobs kept running on this Mac. One switch could not do that: it sent everything away together, and the queue ran one Job at a time wherever the work happened, so a three minute Film would have stood in front of every Job behind it.

- A request for an image, a video or a motion transfer may carry `place`: `"rented"` or `"mac"`. A Film carries it for all its pictures and clips. A Job that says nothing runs where the switch says, as before.
- The queue has two Lanes. Jobs whose work runs on the rented machine are in its Lane and run one at a time there; everything else is in this Mac's Lane and runs one at a time here. The two run beside each other. Jobs still run one at a time for the reason ADR 0001 gives, shared memory, and that reason holds for each machine apart.
- What must hold wherever the work runs is unchanged: the queue, the Library, both Apps and the adults-only check stay on this Mac. Only work ComfyUI does can go; a Film's planning, its sound and its joins are made here.
- A Job that asks for the rented machine while none is set up, or for work it cannot do, is refused as it is queued. One that loses the machine fails and says so. Nothing falls back to this Mac: a Film landing unasked on this Mac's Lane is what the Creator wanted to avoid.
- The machine is not deleted while a Job for it waits or runs. It is deleted fifteen minutes after the last call to it, or two minutes after the switch is turned back by hand.
- With the switch itself on the rented machine, this Mac's ComfyUI is still told to unload, since that switch is for when this Mac is short of memory. A Job that asked by itself leaves this Mac's ComfyUI alone: other Jobs are using it.
- A Director Shot, which draws with FLUX Klein and films with LTX-2.5, is one Job of this Mac's Lane and now runs here whole, whatever the switch says.

Not yet run on a real machine. What the Queue shows as the order of waiting Jobs is worked out as if there were one Lane, so the wait shown for a Job in the other Lane can be too long.

## More machines than one (2026-12-27)

A Film's clips do not wait on each other, and two machines make them in half the time for the same money, since each is paid for half as long. The first long Film on one machine was a wait of hours, so the rented lane now has seats: the first machine, and further ones like it, each with a worker of its own in the queue.

- **How many.** A further machine is added only while it shortens the wait by more than the five minutes it takes to start: with k machines the waiting work takes T / k, so the next one is worth it while T / (k (k + 1)) is over five minutes. An hour of work is worth four, three hours six. Never more than `max_machines` in `rented.json` (eight when it says nothing). The waiting work is counted from what the rented machines' own finished Jobs took; until there are some, from this Mac's starting guess divided by five, which is what the first night showed.
- **A further machine takes a Job only once it answers.** Its worker starts it and waits; meanwhile the Jobs go to the machines that are on. So a machine Google Cloud will not give (none free in the zone, or over the allowance) costs no Job: that seat asks again five minutes later. The first machine is as before: its first Job starts it, and a Job that cannot reach it fails and says so.
- **Each is deleted two minutes after its last Job**, and all of them when Backlot stops. A further machine found left over when Backlot starts is deleted.
- **What does not split.** A Shot of several actions is one Job, made part by part on one machine. Planning, and anything only this Mac does, stays here.
- Each machine has its own name (the first one's with `-2`, `-3`, ...), local port and host key. All read the same bucket.

Not yet run on real machines. The same night Google Cloud had no A100 free in the one zone for over half an hour, so more zones are the next thing this needs.

## Addition, 2026-12-28: a program that is not ComfyUI's may run on the machine

Lip sync (LatentSync 1.6) is the first work on the rented machine that ComfyUI does not do: its packages do not agree with ComfyUI's, and it needs a card this Mac does not have, so it runs nowhere else.

- It is still one Job in the rented lane, one at a time with the others on that machine. ComfyUI there is asked to unload first, since they share the card.
- Its files go to the machine through ComfyUI's own upload and its result comes back through ComfyUI's own fetch, over the tunnel that is already open. Nothing new is opened on the machine.
- The script that runs it is Backlot's own and is sent over SSH with each Job (`setup/rented_lipsync.sh`), so a machine that started before the script changed still runs the current one, and there is one copy of it.
- Its program (code and packages) is built on the first machine that needs it and kept in the bucket as one file, beside the kept ComfyUI. Its model files are in the bucket with the others and are never on this Mac (`model_files.RENTED_ONLY`).

Rejected: a ComfyUI custom node for it (its packages would have to agree with every other node's, and the kept ComfyUI would have to be rebuilt for each change), and a machine of its own for each run (the first runs were made that way by hand: 8 of 23 minutes went to installing).
