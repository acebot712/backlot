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

## Left on the Job on purpose

These are App facts still stored on the Kernel's record. Each waits for the step that moves it, and is not an oversight:

- The Preset choices (`style`, `genre`, `color`, `tempo`, `camera`, `language`), on Backlot's own Jobs only: a Kernel request never carries them. They move to the note when the page can read them from there.
- A Film's and a Scene's links (`params.film`, `scene`, `scene_id` and the rest): they move into the `note` when step 3 needs it.
- An Edit's versions on the picture it edits (`versions`, `vidx`): each Edit becomes a Job of its own, and which version is current becomes each App's own fact.
- Director's own state (`rendered`, `partial`).

## Consequences

Films, Scenes, Elements and the Library are features of Backlot's own App, not of the Kernel: another App that calls their routes gets Backlot's behaviour, and nothing more is promised. A finished file is still served by its name with no check of who asks; that closes with step 4. The name of an App is whatever it says it is, which is enough for one Creator on one Mac and would not be for anything shared.
