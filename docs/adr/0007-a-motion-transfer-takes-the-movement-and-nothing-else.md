# A motion transfer takes the movement and nothing else

The Creator asked on 2026-12-27 for clips of a Character doing a dance that someone else filmed, made on this Mac. Wan Animate 2 does this: a picture of the Character and a video of the movement give a clip of the Character making that movement.

The Kernel runs it as a sixth kind of Job, `animate`, asked at `POST /api/kernel/animate`. It is a kind of its own and not a video Model, because it takes a video as well as a picture, and nothing else a video request carries (frames to start and end on, Beats, a look reference) means anything to it.

## What is decided

- Only the movement is taken from the video. Who is in the clip comes from the picture; the place and the light come from the words. Wan Animate 2's node has no input for the video's own face or background, and the older Wan Animate node, which can put a character into a video's own footage, is not wired and is not to be. A clip that shows a real person's footage with another face on it is not something Backlot makes.
- The words of every such Job, the prompt and the movement alike, are held to the adults-only rule where every Job is queued (`models.keep_adult`). A kind now says for itself that its model is held to the rule (`kinds.add(adults_only=...)`), so the rule is not a list of two kinds.
- Words cannot say who is in a video. That the person in a reference video is an adult, and that the Creator may use it, is the Creator's to confirm for each video before it is uploaded. Backlot does not claim to check it, and its guide says so.
- The clip keeps the sound of the part of the video it followed unless asked not to: a dance without its beat is no use. Whether that music may be published is the Creator's question where he publishes.
- A video is named like a picture, by what made it (`upload:<id>`, `job:<id>`), and never by a path. A video upload is kept under 200 MB and 120 seconds.

## A pose for the picture it starts from

A motion transfer follows best when the Character's picture stands as the person in the video stands, and words do not hold a pose. A picture request may therefore name a Pose picture (`pose`), for FinePorn from text, with or without a Character's LoRA. ComfyUI's own SDPose nodes find the skeleton and a pose LoRA for the Krea 2 family holds the Model to its drawing; the Pose picture itself never reaches the Model.

It took twenty-seven real drafts to get a clean one, and what they showed is worth keeping:

- The pose LoRA is read through the nodes its own page names (ostris/ComfyUI-Krea2-Ostris-Edit, MIT, one file, read whole before it was installed), wired exactly as its example wires them. One switch in that example, `kv_cache` on the model patch, was left off at first: with it off every picture was covered in black shapes, at any strength that held the pose.
- Two wrong causes were chased before that was found: that FinePorn did not match a LoRA made for plain Krea 2 Turbo (it does; Turbo was downloaded, was worse with the switch off and is not needed), and that the pack's patch was stale against this ComfyUI (ComfyUI's own Krea 2 model reads a reference, but not in the way this LoRA was trained).
- The lesson for the next control of this kind: copy its example's settings exactly first, every switch, and change one thing at a time from there.

## Not done yet

- A clip longer than one run of 81 frames (5 seconds at 16 a second). The model continues from the frames before and from where it stopped in the video; that is the next step once one real clip has shown how long a run takes on this Mac.
- A control on Backlot's page. Its feed shows such a clip; asking for one is by the route.
- An Extend or Add sound of such a clip, and its place in a Film.
- A clean timing, and a 5 second clip at 480p. Two real runs of one 2 second clip at 320p kept the character, her clothes and the place in the words and followed the movement closely. The first took 26 minutes with the Mac deep in swap, the second 16 with another App's chat model unloaded: 25 seconds a step in place of 130. The model needs about 25 GB, so it is usable here only while nothing else large is loaded, and the rented machine (ADR 0006) is the other place for it.

## A long transfer is one clip, carried on (2026-12-28)

A transfer was five seconds at most, one run of the model. A 48 second clip was first made as ten separate transfers with a short crossfade between them, and it jumped at every join: at the same moment of the video, two neighbouring pieces differed nine times as much as two frames next to each other do, because each piece places the character a little differently. The node has a way to carry on (it starts a run on the frames the one before ended on, and seeks on in the video), and a transfer of up to a minute is now made that way in one Job. A video that has cuts of its own is another matter: carried across a cut, one setup would be smeared into the next, so such a video should be cut where it cuts and each part made by itself. That is not built.
