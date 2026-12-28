# A motion transfer takes the movement and nothing else

The Creator asked on 2026-12-27 for clips of a Character doing a dance that someone else filmed, made on this Mac. Wan Animate 2 does this: a picture of the Character and a video of the movement give a clip of the Character making that movement.

The Kernel runs it as a sixth kind of Job, `animate`, asked at `POST /api/kernel/animate`. It is a kind of its own and not a video Model, because it takes a video as well as a picture, and nothing else a video request carries (frames to start and end on, Beats, a look reference) means anything to it.

## What is decided

- Only the movement is taken from the video. Who is in the clip comes from the picture; the place and the light come from the words. Wan Animate 2's node has no input for the video's own face or background, and the older Wan Animate node, which can put a character into a video's own footage, is not wired and is not to be. A clip that shows a real person's footage with another face on it is not something Backlot makes.
- The words of every such Job, the prompt and the movement alike, are held to the adults-only rule where every Job is queued (`models.keep_adult`). A kind now says for itself that its model is held to the rule (`kinds.add(adults_only=...)`), so the rule is not a list of two kinds.
- Words cannot say who is in a video. That the person in a reference video is an adult, and that the Creator may use it, is the Creator's to confirm for each video before it is uploaded. Backlot does not claim to check it, and its guide says so.
- The clip keeps the sound of the part of the video it followed unless asked not to: a dance without its beat is no use. Whether that music may be published is the Creator's question where he publishes.
- A video is named like a picture, by what made it (`upload:<id>`, `job:<id>`), and never by a path. A video upload is kept under 200 MB and 120 seconds.

## Not done yet

- A clip longer than one run of 81 frames (5 seconds at 16 a second). The model continues from the frames before and from where it stopped in the video; that is the next step once one real clip has shown how long a run takes on this Mac.
- A control on Backlot's page. Its feed shows such a clip; asking for one is by the route.
- An Extend or Add sound of such a clip, and its place in a Film.
- A clean timing, and a 5 second clip at 480p. Two real runs of one 2 second clip at 320p kept the character, her clothes and the place in the words and followed the movement closely. The first took 26 minutes with the Mac deep in swap, the second 16 with another App's chat model unloaded: 25 seconds a step in place of 130. The model needs about 25 GB, so it is usable here only while nothing else large is loaded, and the rented machine (ADR 0006) is the other place for it.
