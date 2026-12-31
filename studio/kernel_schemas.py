"""The shape of each request the Kernel's own routes take (kernel_api.py). Nothing here is an App's: no Preset, no
Collection, no Element."""
from pydantic import BaseModel


class KernelImage(BaseModel):
    """An image asked of the Kernel: used exactly as written. No Preset is applied and an @Name is only text."""
    prompt: str
    model: str = "flux"
    size: str = "1:1"  # an aspect ratio
    quality: str = "fast"
    seed: int = -1
    refs: list[str] = []  # reference images, each named by what made it: job:<id> or upload:<id> (pictures.py)
    negative: str = ""  # added to the Model's own negative prompt, never in its place; left out where the Model reads none
    lora: str = ""  # one LoRA to apply: its file name in model storage's loras folder (lora.py); FinePorn from text only
    lora_strength: float | None = None  # how strongly, above 0 and at most 2; 1.0 when left out
    pose: str | None = None  # a picture of a person in the pose wanted, named like any picture (pose.py); FinePorn from text only
    pose_strength: float | None = None  # how firmly the pose is held, above 0 and at most 2; 1.0 when left out
    place: str | None = None  # where its work runs: "mac" or "rented" (places.py); left out, where Backlot's switch says
    count: int = 1
    note: dict | None = None  # the asking App's own data for these Jobs: kept and given back, never read


class Beat(BaseModel):
    prompt: str  # what happens in this part of the clip
    end_image: str | None = None  # a picture this part should arrive at (an anchor): job:<id>, upload:<id>, or for Backlot's own page a path


class KernelVideo(BaseModel):
    """A video asked of the Kernel: used exactly as written. No Preset is applied and an @Name is only text."""
    prompt: str
    model: str = "ltx"
    size: str = "16:9"
    res: str = "720p"
    fps: int = 24
    quality: str = "draft"
    seconds: str = "4"
    seed: int = -1
    image: str | None = None  # a start frame, named by what made it: job:<id> or upload:<id> (pictures.py)
    end_image: str | None = None  # named the same way, as is a beat's end_image
    look_image: str | None = None
    sound: bool = False  # a clip from a Model with no sound is given a soundtrack once it is done
    beats: list[Beat] = []
    negative: str = ""  # as for an image; no video Model reads one yet, so it is left out with a sentence
    place: str | None = None  # where its work runs: "mac" or "rented" (places.py); left out, where Backlot's switch says
    count: int = 1
    note: dict | None = None


class EstimateOne(BaseModel):
    kind: str  # image, video, director, extend, sound or any other kind of Job
    settings: dict = {}  # the settings it would be asked with (quality, model, res, seconds, fps and the like)


class EstimateReq(BaseModel):
    requests: list[EstimateOne]  # one or several; the answer has their seconds in the same order


class KernelExtend(BaseModel):
    seconds: float = 4  # seconds to add, 1 to 20
    prompt: str = ""  # what happens in the added seconds, used as written; empty keeps the source's own prompt
    seed: int = -1
    keep_last_frame: bool = False  # also save the longer video's last frame as a picture (the result's "final")
    note: dict | None = None  # the asking App's own data for this Job: kept and given back, never read


class KernelMusic(BaseModel):
    """Music for a video: the same picture with a track of instrumental music made for it."""
    video: str  # the video: upload:<id>, or job:<id> for the video a Job made
    prompt: str  # what the music is like, in a few words: "slow, sultry, deep bass, soft electric piano"
    bpm: int = 90  # beats a minute, 40 to 200: choose it so a Shot lasts a whole number of bars
    bar: str = "4"  # beats to a bar: 2, 3, 4 or 6
    key: str = "E minor"  # a note and major or minor
    place: str | None = None  # where its work runs: "mac" or "rented" (places.py); left out, where Backlot's switch says
    seed: int = -1
    note: dict | None = None


class KernelRefine(BaseModel):
    """A finished video made smoother, larger, or both. The video itself is not changed."""
    video: str  # the video: upload:<id>, or job:<id> for the video a Job made
    smooth: bool = True  # redraw stuck frames and double the frames a second
    enlarge: bool = True  # double the width and the height
    parts: int = 1  # Jobs to cut the work into, 1 to 8, so several rented machines can share it
    place: str | None = None  # where its work runs: "mac" or "rented" (places.py); left out, where Backlot's switch says
    seed: int = -1  # nothing here is drawn by chance; kept so every Job is asked for the same way
    note: dict | None = None


class KernelLipsync(BaseModel):
    """A lip sync: a video with its mouth drawn again to match speech. Runs on the rented machine only."""
    video: str  # the video: upload:<id>, or job:<id> for the video a Job made
    sound: str | None = None  # the video whose sound is the speech, when it is not the video's own
    place: str | None = None  # "rented" or left out: it runs nowhere else
    seed: int = -1
    note: dict | None = None


class KernelAnimate(BaseModel):
    """A motion transfer: the character in a picture, moving the way a video moves. Used exactly as written."""
    prompt: str  # what the character looks like and where they are: the looks and the place, not the movement
    motion: str = ""  # the movement in a few words ("a person dancing"); empty lets the prompt stand for it
    image: str  # the picture of the character: job:<id> or upload:<id>
    video: str  # the video of the movement: upload:<id>, or job:<id> for the video a Job made
    size: str = "9:16"
    res: str = "480p"
    seconds: str = "auto"  # 1 to 5; auto is as much of the video as there is, up to 5
    start: float = 0  # seconds into the video where the movement to follow begins
    sound: bool = True  # the clip keeps the sound of the part of the video it followed; false leaves it silent
    strength: float | None = None  # how firmly the movement is followed, above 0 and at most 4; 1.0 when left out
    guide: str | None = None  # what is taken from the video: "pose" (the movement of one person; left out) "outlines" (every frame's outlines) or "outlines_vace" (the same, by the model a LoRA fits best)
    lora: str | None = None  # with the outline guide: a likeness trained for the video model, named without its _high_noise/_low_noise.safetensors endings
    lora_strength: float | None = None  # above 0 and at most 2; 1.0 when left out
    after: str | None = None  # with "outlines_vace": the clip this one carries on from, job:<id> or upload:<id>; its last 9 frames open the new clip, which then follows the video from start
    place: str | None = None  # where its work runs: "mac" or "rented" (places.py); left out, where Backlot's switch says
    seed: int = -1
    note: dict | None = None


class KernelSound(BaseModel):
    prompt: str = ""  # what should be heard, used as written; empty lets the picture decide
    seed: int = -1
    note: dict | None = None
