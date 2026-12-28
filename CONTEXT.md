# Backlot

Backlot (formerly Local Studio) is a personal image and video studio that runs entirely on one person's Mac. It exists so a solo creator can make images, edits and short films with open models, with no account, no credits and nothing leaving the machine.

## Language

### People and scope

**Creator**:
The one person using the studio on their own machine. There is no other kind of user.
_Avoid_: User account, member, team, customer

**Local**:
Everything happens on machines the Creator controls: this Mac, which always holds the queue, the Library and every rule about what may be made, and, for a Job's work only, a machine the Creator rents. No service of another company is called.
_Avoid_: Offline mode, cloud (a rented machine is the Creator's own for the time it is rented, not a service)

**Lane**:
One line of the queue whose Jobs run one at a time. This Mac has one, and the Rented machine has one; the two run beside each other, since work there takes none of this Mac's memory.
_Avoid_: Worker, thread, pool

**Seat**:
One rented machine's place in the rented Lane. The Lane has a Seat for each rented machine that is on, and each Seat runs one Job at a time.
_Avoid_: node, worker (that is the thread), replica

**Rented machine**:
A computer with a GPU that the Creator rents and controls, where the work of a Job that ComfyUI runs can be done when the Creator switches to it. It holds no queue, no Library and no rule: it is given one Job's words and pictures, and what it makes comes home.
_Avoid_: Cloud, server, remote, worker

### Making things

**Generation**:
One image or video the studio made, with the settings and seed that produced it.
_Avoid_: Asset, output, render (as a noun), media

**Kernel**:
The part of Backlot that runs Models and keeps the queue of Jobs: it takes a request, makes a Job and keeps what the Job made. It knows nothing of Films, the Library or any other feature an App builds on it.
_Avoid_: engine, backend, core

**Kind**:
What a Job is a Job of: an image, a video, an Extend, sound for a video, a join or a Motion transfer, which the Kernel runs itself, or one an App adds, such as a Director Shot. The Kernel runs every kind on its one queue and knows nothing of what an added kind is for.
_Avoid_: job type, task

**App**:
A program that asks the Kernel for Jobs: Backlot's own page and features, or another such as Parlor. Every Job says which App asked for it, and an App sees and changes only its own.
_Avoid_: client, caller, owner (the owner is the Creator)

**Job**:
A request waiting for or running on the machine. Jobs run one at a time, in order, because they share the GPU.
_Avoid_: Task, run

**Model**:
An image or video model the studio can run, such as FLUX Klein or Wan 2.2. Each Model has things it can take and make (reference images, a start or end frame, sizes, lengths, a frame rate, qualities, Looks), and it is either on this Mac or not. A request a Model cannot do is refused in plain words before it is queued.
_Avoid_: Checkpoint, engine, backend

**Workflow**:
Several Jobs queued as one piece of work, such as the images of a Character sheet. Each Job is one step, and steps can be gathered into named groups; the studio shows them together, live: the step it is on, each result as it finishes, how long each step took and the time left for all of them.
_Avoid_: Batch, pipeline, run

**Shot**:
One continuous take with one camera move: the unit a Film is planned in, and the one Director planned.
_Avoid_: Clip (for a planned shot), scene

**Director**:
The first way the studio planned a Shot, now folded into Film (ADR 0004): the Creator says who, where and what happens; the studio proposes a Plan; the Creator approves it; the studio renders a start frame, a final frame and the video between them. It no longer has a tab. Existing Director Shots can be planned again, and Scenes are still built from them.
_Avoid_: Anime Studio, story mode, auto mode

**Scene**:
A short sequence of Shots that follow each other, each linked to the one before by a Join, assembled into one video. Built by hand, one Shot at a time.
_Avoid_: Episode, sequence, project

**Join**:
How a Shot follows the previous Shot in a Scene: a Continue starts on the previous Shot's final frame; a Cut changes the angle with the same Elements and look but no shared frame.
_Avoid_: Transition, link

**Plan**:
Director's editable proposal for one Shot: camera move, start frame, final frame, motion and the reason the ending works. Nothing is rendered until the Creator approves it.
_Avoid_: Script, storyboard, shot list

**Film**:
The one way to plan video. A film, or a single moment, made from one prompt: the studio writes an Outline, draws the cast, the places and a Storyboard, waits for the Creator to approve the Storyboard, then renders every Shot and joins them. The largest story unit the studio has.
_Avoid_: Movie, episode, project, auto mode

**Outline**:
The studio's written proposal for a Film: the story in a sentence, one look for every picture, the cast, the places, and the Film's scenes broken into Shots.
_Avoid_: Script, screenplay, treatment, Plan (that is one Shot's)

**Storyboard**:
The first frame of every Shot of a Film, and a last frame where a Shot must end on an exact picture, drawn for review before any video is rendered. The Creator can redraw any frame from a new caption.
_Avoid_: Plan, shot list, keyframes

**Written Outline**:
An Outline the Creator, or whoever directs for them, wrote whole and handed in, so that nothing is planned by the studio. It can say what the studio's own planning cannot keep track of from one scene to the next: each character's Outfits, and which Shots continue.
_Avoid_: plan (that is one Shot's), script, shot list

**Outfit**:
What a character wears at one point of a Film's story, nothing at all included. A Film's Outfits are in story order, each has a picture of the character in it, and a Shot that names one has its frames drawn from that picture, so a cut does not change what a character is wearing.
_Avoid_: look (that is the Film's visual style), state, costume

**Continuing Shot**:
A Shot that starts on the very picture the Shot before it ends on, so that the two play as one take with no cut. Where the Shot before ends on a drawn picture, a change the video cannot make by itself (a garment coming off) is shown between the two pictures.
_Avoid_: chained shot (a Beat is a part of one video), extension

**Setup**:
One place the camera stands in a Film. Every Shot from the same Setup shows the same room from the same side; a Film of one person usually has two or three.
_Avoid_: angle, scene (that is a stretch of story)

**Edit**:
A change to an existing image that keeps everything else, saved as a new version of the same Generation with undo and redo.
_Avoid_: Variation (that is a new Generation with a new seed)

**Region edit**:
An Edit limited to an area the Creator paints on the image, with a description of the change. Removing an object is a Region edit with nothing put back.
_Avoid_: Inpaint, mask edit, point edit

**Extend**:
Making an existing video longer from its last moment, keeping what is already there.
_Avoid_: Continue, outpaint (that is for images)

**Pose picture**:
A picture of a person in the pose a new picture's person should take. Only the pose is taken from it; who is in the new picture, what they wear and where they are come from the words.
_Avoid_: ControlNet, skeleton, OpenPose (those are how it is done), reference image (that says who or what is in the picture)

**Motion transfer**:
A clip of the character in a picture moving the way a video moves. Only the movement is taken from the video: who is in the clip comes from the picture, and the place from the words. It never puts a face onto the video's own footage.
_Avoid_: Face swap, deepfake, pose transfer, animate (as a noun)

**Beat**:
One further part of a video asked for in one request: what happens in it, and optionally a picture it arrives at. Each Beat starts on the last frame of the part before it, and the parts come out as one video from one Job. Extend adds to a video that is finished; Beats are planned before any of it is made. In a Film on a Model that makes Beats, a Shot can carry up to three actions without a cut, each made as one part; a cut is then only a change of camera setup.
_Avoid_: segment, chunk, chapter

**Add sound**:
Giving a finished video (a clip, or a Film of up to 30 seconds) a soundtrack made from its own picture, as a new Generation with the same picture; the source keeps what it had.
_Avoid_: Foley, dub, soundtrack generation, video-to-audio

**Retake**:
Regenerating one stretch of an existing video while keeping the rest.
_Avoid_: Redo, re-render, inpaint

**Variation**:
A new Generation from the same request with a different seed or size.
_Avoid_: Edit, retry

### Reusable building blocks

**Element**:
A saved character, location or prop with a reference image, used by name with @ in any prompt to keep it consistent.
_Avoid_: Asset, Soul, cast member, reference (on its own)

**Character sheet**:
Several views of one character Element (front, side, back, expressions) generated from its reference image and stored on the Element.
_Avoid_: Turnaround, model sheet, Soul ID

**Template**:
A ready-made starting prompt and aspect ratio for a common kind of image, optionally using the Creator's photo.
_Avoid_: Preset (presets are the style, genre, color and tempo pickers), effect

**Preset**:
A named choice of style, genre, color, tempo, frame rate or spoken language that is added to a prompt.
_Avoid_: Template, filter

**Next step**:
Something the Creator can do with a finished Generation: bring a picture to life, change it, try another Look, make more like it, make a video longer, grow a Shot into a Scene. The studio says which Next steps a Generation has and, for one that cannot be taken, why.
_Avoid_: Action, option, follow-up

**Recipe**:
The prompt, settings and seed of a Generation as plain text the Creator can copy, keep or paste anywhere, and paste back into the studio to reproduce it. It names Elements but does not carry their images. The only form of sharing the studio has.
_Avoid_: Share link, community prompt, published prompt

### Organizing

**Library**:
Everything the Creator has: Uploads, Elements, Generations and Liked.
_Avoid_: Gallery, workspace, project

**Collection**:
A named folder the Creator puts Generations into. A Generation can be in several.
_Avoid_: Folder, album, project, board
