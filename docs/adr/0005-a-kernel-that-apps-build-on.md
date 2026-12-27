# Backlot is a Kernel that Apps build on

Decided 2026-12-27.

Backlot began as one program: the page, the Films and the Library, and the code that runs Models and keeps the queue, all in one. Then a second program, Parlor, was built on it over HTTP alone, and three things showed. Its Jobs landed in the Creator's own feed and Library. It had to work around what the interface did not offer. And a new way of making a video could not be tried without changing Backlot itself. Two programs on one interface means the split is already real, so we name it.

The **Kernel** is what runs Models and keeps the queue of Jobs. An **App** is a program that asks it for Jobs: Backlot's own page and features are one App, and Parlor is another. The Kernel knows nothing of Films, the Library or any other feature an App builds on it. We chose this over keeping one program because the Creator wants Backlot to be the base of more than one image and video app, and over two installs because it must stay one command to start and one thing to keep up to date.

It is reached in six steps, in this order: (2) the Job record holds only Kernel facts and says which App asked; (1) the Kernel takes a request that is already resolved, with Presets and Elements applied by the App beforehand; (3) the worker starts without Films; (4) a picture is named by an id, not by a path on this Mac; (5) the Kernel and Backlot's own App become two sets of routes in one process; (6) an App hears a Job change instead of asking. The numbers are the candidates of the review that led here.

## What the first step did

- Every Job carries `app`. An App names itself in the `X-Backlot-App` header; a request with none is Backlot's own. Nothing checks the name: Backlot has no accounts (ADR 0001), so it keeps Jobs apart and guards nothing.
- An App lists, reads, changes and removes only its own Jobs. Another App's Job answers as if it were not there.
- The queue shows every App's running and waiting Jobs, as which App, what kind and how long, and nothing of what was asked for. Backlot's own page may cancel another App's Job while it waits, since the queue is the Creator's; it cannot remove what another App made.
- Likes and Collections are the Library's own, kept by Job id in `library.json`. They were on the Job until now and moved once, on first start, with the Job store as it was kept beside it (`jobs.json.before-apps`).
- A Job can carry one `note`: the asking App's own data, kept and given back, never read by the Kernel.
- Jobs from before say nothing of who asked. They are Backlot's own and stay in its Library, and any App may read one by id (`shared`), because Parlor still draws from pictures it made then.

## What the second step did (2026-12-27)

- The Kernel has its own way in: `POST /api/kernel/image` and `POST /api/kernel/video` take a request and use it exactly as written. Backlot's own routes still apply its Presets and Elements, and then queue the same kind of Job. Parlor asks the Kernel.
- A request can carry a negative prompt. It is added to the Model's own and never replaces it, so what a Model's own negative prompt is there to keep out stays out.
- The rule that an adults-only Model is given no words that name a child is the Kernel's, checked as every Job is queued (`models.keep_adult` in `jobs.enqueue`): on what was asked, on what that was resolved to, and on every part of a chained clip. No route and no App goes round it, and nothing an App sends turns it off. It was a check on the way in to two routes; a Job queued another way was not read.

## What the third step did (2026-12-27)

- The Kernel starts alone. `kernel.py` is its start: the five kinds of Job it runs itself (an image, a video, an Extend, sound for a video, a join), the one worker, and Quit. Loading it loads none of Backlot's own features, and `kernel_alone_test.py` fails if that stops being true. Before, the table of what runs each kind imported Films, Scenes, Edits and Director, so there was no Kernel to start without them.
- A kind of Job is added by one call (`kinds.add`): what runs it, what it loads, how long it is expected to take and what the Queue calls it. The Kernel adds its five that way and Backlot's own App adds four more (a Director Shot, and the Plan, Outline and Improve the planner writes), in `pipeline.py`. Only code in this process can add a kind. An App outside it, such as Parlor, builds from the Kernel's five over HTTP: a kind's runner is Python that shares the worker and the Mac's memory, and there is no safe way to take that from another program.
- The Kernel keeps one thing of the planner: asking it a question (`llm.ask`). What it is asked is each App's own.
- An Extend can be asked to keep its last frame (`keep_last_frame`). A Scene asks, so its next Shot can continue from it; the Extend runner no longer knows what a Scene is.
- A join is given clips, a size, a frame rate and optional sound layers. Which Scene or Film it belongs to is that feature's own note on the Job.
- The Kernel gives a silent clip its sound when the clip was asked for with sound, for whichever App asked. It no longer checks for a Film (a Film asks for no sound on its clips) and no longer files anything.
- The Kernel says when a Job is queued (`jobs.on_queued`), as it says when one ends. The Library listens: a Generation made from another (an Extend, sound) joins that one's Collections, in one place instead of three.
- Extend and Add sound use their words as written. Turning an `@Name` into a plain name is done by Backlot's own routes and features before they ask.

Considered and not done: a registry that an App fills over HTTP (see above), and moving the files into two folders now (the owner's own test files import these modules by their present names; step 5 moves them).

## What the fourth step did (2026-12-27)

- A picture is named by what made it: `job:<id>` for one a Job made (an image Job's picture, or the last frame a video Job kept), `upload:<id>` for one that was uploaded. Every picture a request starts from takes a name: a start frame, an end frame, a look reference, reference images, and a chained part's end picture. Before, each was an absolute path on this Mac, so an App first asked where a Job's file was and sent that path straight back.
- The Kernel's own routes take names only and refuse a path with a sentence that says how to name one. Backlot's own routes take either, since its page still sends paths, and keep the file on the Job as the page reads it. The page moves in step 5.
- A Job asked for by name keeps the names. The Kernel finds the files as the Job runs, for the App that asked. A picture removed in between fails the Job with a sentence saying which, and a picture a waiting Job names cannot be trashed.
- An App can name only what it may read: its own Jobs and uploads, a Job from before Jobs said who asked, and a Job shared with it. An upload says which App made it by where it is kept, and each App lists only its own.
- Backlot's own page can share one of its Jobs with an App by name (`POST /api/jobs/{id}/share`). This is how a picture the Creator made in Backlot reaches Parlor: pasting its link there asks for the share once, in Backlot's name, and from then on Parlor reads it, fetches it and draws from it as Parlor. Nothing is copied, and nothing else of the Creator's is shown.
- An App fetches what a Job made through the Job (`GET /api/jobs/{id}/file`). A file asked for by its name is given to Backlot's own page as before, and to another App only when one of the Jobs it may read made it.

Considered and not done: refusing a named App every file by name. Parlor remembers each of its pictures by that name, and an edited picture has several files under one Job, so every picture it already holds would have stopped loading. A Share button in Backlot's page waits until something other than a pasted link needs it.

## What the fifth step did (2026-12-27)

- The Kernel has its own routes, all under `/api/kernel/`, in a module of their own (`kernel_api.py`) that loads none of Backlot's App: make an image or a video, make a video longer, give it sound, upload a picture, list and read your Jobs, fetch a Job's file, cancel, remove, the queue, an estimate, the options and health. Backlot's own routes are added to the same app by `api.py`.
- Before, an App borrowed Backlot's own routes for everything but making an image or a video, and got Backlot's App mixed in: a Job read carried the Library's facts and the "what next" list, the options carried Presets and Film settings, and Extend and Add sound turned an `@Name` into a plain name.
- A Job as the Kernel shows it is Kernel facts only. A finished one says whether it can be made longer or given sound (`can`), which is all Parlor read from the "what next" list.
- Backlot's own routes answer Backlot's own page and commands. A request that names another App is refused with a sentence that points to the Kernel's routes. Still answered for an App: a finished file by its name (step 4), the schema and the guide, and an Edit.
- The Kernel can be served alone (`server.py --kernel`): only its routes, no page. `kernel_alone_test.py` starts it that way and makes a picture through it as an App would.
- Parlor asks only the Kernel's routes, but for an Edit.

Considered and not done:

- An Edit as a Kernel route. In Backlot an Edit becomes the next version of its picture, with undo and redo kept on that picture; Parlor leans on all of it, and its pictures are made every night. Making each Edit a Job of its own, with each App keeping its own version history, is a step of its own.
- Moving the files into two folders. The owner's own test files import these modules by their present names; a test already holds the Kernel's modules to loading no App. A step of its own if those import lines may be changed.
- Moving Backlot's page from paths to picture names. Its own routes take both, so nothing is broken.

## What the sixth step did (2026-12-27)

An App learned of its Jobs only by asking again and again: Parlor asked about each of its open Jobs every 2 seconds. The Creator agreed to the small version of this step, since asking works and no App is going to run far from the Kernel.

- `GET /api/kernel/events` is one stream, as Server-Sent Events, of the asking App's Jobs as they change. It opens with the App's Jobs that are waiting or running, then says it is ready, then sends each change: queued, started and ended at once, progress at most twice a second for each Job. Each event is the whole Job as `GET /api/kernel/jobs/{id}` shows it.
- An App hears what it may read and nothing else: its own Jobs and the ones shared with it by name.
- Nothing is replayed. A stream that is opened again starts from what is waiting or running now, and a Job's own read stays the truth; a listener keeps asking, slowly, in case it missed something.
- Inside the Kernel a third hook, `jobs.on_changed`, is called after every change to a Job. The two that were there (`on_queued`, `on_ended`) are untouched: Films, Scenes, Edits and the Library depend on exactly when those fire.
- Backlot stops within about 4 seconds while a stream is open: the server gives open connections 3 seconds when it is told to stop.
- Parlor follows the stream and asks about a Job only when it hears of it, and about every open one each 30 seconds; with the stream down it asks every 2 seconds as before.

Not done, on purpose: Backlot's own page still reads its whole Job list every 1.5 seconds, which also carries the queue's order, the estimates and the engine light.

## Left on the Job on purpose

These are App facts still stored on the Kernel's record. Each waits for the step that moves it, and is not an oversight:

- The Preset choices (`style`, `genre`, `color`, `tempo`, `camera`, `language`), on Backlot's own Jobs only: a Kernel request never carries them. They move to the note when the page can read them from there.
- A Film's and a Scene's links (`params.film`, `scene`, `scene_extend`). Step 3 moved the one the Kernel's own code read, a join's Scene, into the `note`. The rest are read only by Films, Scenes and the page, and move with them. One stand-in reads `film`: in test mode a Film's clip is made to move, since a Film checks its clips for a still picture.
- What Backlot's four kinds load, and that nothing overtakes the three the planner writes, is still said in `models.py` (`LOADS`, `engine`) and not where the kinds are added. The owner's own checks of that file read it there. `models.status` also still answers for "director" and "film".
- `llm.py` still answers to the old names of what moved out of it (Improve, a Shot's Plan), fetching each from its new home only when asked. The owner's own checks call them there.
- An Edit's versions on the picture it edits (`versions`, `vidx`): each Edit becomes a Job of its own, and which version is current becomes each App's own fact.
- Director's own state (`rendered`, `partial`).

## Consequences

Films, Scenes, Elements and the Library are features of Backlot's own App, not of the Kernel: another App that calls their routes gets Backlot's behaviour, and nothing more is promised. A finished file was served by its name with no check of who asked; step 4 closed that for every App but Backlot's own page. The name of an App is whatever it says it is, which is enough for one Creator on one Mac and would not be for anything shared.
