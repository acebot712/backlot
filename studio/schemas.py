"""Request shapes: what each route of the API takes, as the page and a script send it. Shapes and defaults only; the
rules a request must pass belong to the module that makes the thing (generations, films, scenes, edits)."""
from pydantic import BaseModel, Field

from .kernel_schemas import Beat, EstimateOne, EstimateReq, KernelImage, KernelVideo  # noqa: F401 (the Kernel's own request shapes)


class Presets(BaseModel):
    style: str = "auto"
    genre: str = "auto"
    color: str = "auto"
    tempo: str = "auto"
    language: str = "auto"
    camera: str = "auto"  # a CAMERAS key, video only


class PlannedStep(BaseModel):
    step: str = Field(max_length=80)
    group: str = Field("", max_length=80)


class Workflow(BaseModel):
    """Marks a Job as one step of a workflow: several Jobs queued as one piece of work, shown together in the queue."""
    id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")  # the same on every Job of the workflow
    name: str = Field("", max_length=80)  # shown to the Creator
    step: str = Field("", max_length=80)  # this Job's label within the workflow
    group: str = Field("", max_length=80)  # the part of the workflow this Job belongs to ("views", "background"), if any
    total: int | None = Field(None, ge=1, le=200)  # how many steps the workflow will have, when not all are queued at once
    # every step of the workflow in order, so steps not queued yet show with their names; enough to send with one Job
    plan: list[PlannedStep] | None = Field(None, max_length=200)


class ImageReq(Presets):
    prompt: str
    size: str = "1:1"  # an aspect ratio, or "ref": match the first reference image
    count: int = 1
    quality: str = "fast"  # draft = distilled at storyboard speed, fast = distilled, max = base
    model: str = "flux"  # an image Model's id (models.py); only FLUX Klein reads reference images
    seed: int = -1
    refs: list[str] = []  # absolute paths of reference images, up to 10
    edit_of: str | None = None  # job id of the image being edited (its current version is ref 0)
    lora: str = ""  # one LoRA to apply: its file name in model storage's loras folder (lora.py); FinePorn from text only
    lora_strength: float | None = None  # how strongly, above 0 and at most 2; 1.0 when left out
    pose: str | None = None  # a picture of a person in the pose wanted (pose.py); FinePorn from text only
    pose_strength: float | None = None  # how firmly the pose is held, above 0 and at most 2; 1.0 when left out
    place: str | None = None  # where its work runs: "mac" or "rented" (places.py); left out, where Backlot's switch says
    workflow: Workflow | None = None
    collections: list[str] = []  # Collections the new Generation goes into as it is queued
    note: dict | None = None  # the asking App's own data for this Job: kept and given back, never read by Backlot


class VideoReq(Presets):
    prompt: str
    size: str = "16:9"  # aspect ratio
    res: str = "720p"
    fps: int = 24
    count: int = 1
    quality: str = "draft"  # draft = distilled, final = two-stage
    seconds: str = "4"  # 1 to 20, or "auto"
    model: str = "ltx"  # a video Model's id (models.py); Wan 2.2 needs a start image
    seed: int = -1
    image: str | None = None  # absolute path of a start image (first frame)
    end_image: str | None = None  # last frame the video should arrive at
    look_image: str | None = None  # look/identity reference, guides without being shown
    sound: bool = False  # a clip from a Model with no sound is given a soundtrack made from its picture once it is done (MMAudio)
    beats: list[Beat] = []  # more parts, each `seconds` long and starting on the last frame of the part before (Wan 2.2 and DaSiWa)
    workflow: Workflow | None = None
    collections: list[str] = []  # Collections the new Generation goes into as it is queued
    note: dict | None = None  # the asking App's own data for this Job: kept and given back, never read by Backlot


class DirectorReq(Presets):
    who: str
    where: str
    what: str
    size: str = "16:9"
    res: str = "720p"
    fps: int = 24
    quality: str = "draft"
    seconds: str = "5"
    seed: int = -1


class RenderReq(DirectorReq):
    plan_id: str | None = None
    plan: dict
    workflow: Workflow | None = None
    collections: list[str] = []  # Collections the new Generation goes into as it is queued
    note: dict | None = None  # the asking App's own data for this Job: kept and given back, never read by Backlot
    retry_of: str | None = None  # a failed or cancelled director job: frames it finished are reused when still valid


class RecipeReq(BaseModel):
    text: str


class SceneReq(BaseModel):
    from_job: str  # a finished director job: the Scene's first Shot
    name: str = ""


class SceneShotReq(BaseModel):
    what: str  # what happens next; who, where, Elements and Presets come from the Scene
    join: str = "cut"
    seconds: str | None = None  # this Shot's length; the Scene's (the first Shot's) by default
    camera: str = "auto"  # a CAMERAS key for this Shot only
    seed: int = -1


class FilmReq(BaseModel):
    prompt: str  # the whole idea, and all a Film needs; @Name uses a saved character Element as cast
    seconds: int | None = None  # the Film's length; None: what the prompt says, else 20 s
    name: str = ""
    size: str | None = None  # the shape; None: what the prompt says, else 16:9
    res: str = "480p"
    fps: int = 24
    quality: str = "draft"
    video_model: str = "ltx"
    image_model: str = "flux"  # draws the cast and place pictures; every Shot's frames are FLUX Klein's, drawn from those
    redraw: float = 0  # with another image_model: that Model redraws each Shot frame over FLUX Klein's by this much (0: not at all)
    auto: bool = False  # render straight through, with no pause at the Storyboard
    sound: bool = True  # a Film whose video Model is silent gets sound mixed from layers (MMAudio): effects for each Shot, ambience for each scene
    collections: list[str] = []  # Collections every Generation of the Film goes into
    script: bool = False  # wait once the Outline is written, for the Creator to read, change and approve it before anything is drawn
    frames: str = "draft"  # how each Shot's frames are drawn by the Film's own image Model: "draft" (two thirds the size, quick) or "fast" (full size: more of a face that is far from the camera)
    speed: float = 1  # how much faster each clip plays in the joined Film (1 to 2): 1.25 for a video Model that moves as if in slow motion
    trim: float = 0  # seconds taken off the end of each clip when the Film is joined (up to 2), so a cut lands while something still moves
    plan: dict | None = None  # the Outline, written by the Creator instead of the planner: the look, the cast, the places, each character's looks, and every Shot with the look it shows (docs/api.md)
    lora: str = ""  # a LoRA for every picture the Film's own image Model draws: who a character is (a file in model storage's loras folder)
    lora_strength: float | None = None
    speech: bool = False  # the planner may give a Shot a line to say; such a Shot is filmed by the talking Model (MiniMax H3), with lip sync
    voice: str = ""  # with speech: how the voices sound, in a few words ("warm, low and soft"); every line is spoken that way
    place: str | None = None  # where the Film's pictures and clips are made: "mac" or "rented"; left out, where the switch says.
    #                           Its planning, its sound and its joins are always made on this Mac


class FilmScriptReq(BaseModel):
    cast: list[dict] = []  # [{"index": 0-based, "spec": the new description}]
    places: list[dict] = []  # [{"index": 0-based, "spec": the new description}]
    shots: list[dict] = []  # [{"scene", "shot" (0-based), "start", "action", "end"}]: each of the three optional


class FilmRedrawReq(BaseModel):
    scene: int  # 0-based
    shot: int  # 0-based
    which: str = "start"  # start | end
    caption: str | None = None  # a new caption for that frame; the old one when left out
    strength: float | None = None  # how much the Film's own image Model redraws this Shot (0.2 to 0.9); None: the Film's
    keep_layout: bool = False  # redraw over the layout the frame already has, without laying it out again


class FilmPartReq(BaseModel):
    kind: str  # cast | place
    index: int  # 0-based, as in the Film's cast or places
    spec: str | None = None  # a new description; the old one when left out
    shots: bool = True  # also redraw every Shot that shows it


class SceneNameReq(BaseModel):
    name: str


class SceneOrderReq(BaseModel):
    shots: list[str]  # the Scene's Shot ids (its entries' "shot"), every one exactly once, in the new order


class SceneReplaceReq(BaseModel):
    take: str  # a finished director job: the new take
    confirm: bool = False  # proceed even though the Shot after this one is a Continue


class EditReq(BaseModel):
    instruction: str = ""  # empty with a mask is a Remove
    quality: str = "fast"
    mask: str | None = None  # data:image/png;base64 at the image's own size: white = change, black = keep
    model: str = "flux"  # who draws the change: FLUX Klein changes what is asked and keeps the rest; another image Model redraws the whole picture over itself
    strength: float = 0.5  # with another Model: how much of the picture it redraws (0.2 to 0.9)


class EnhanceReq(BaseModel):
    prompt: str
    kind: str = "image"  # image, video or film (a Film idea, told more fully)
    model: str = ""  # the image model the prompt is for: one that reads tags gets tags back
    seconds: int | None = None  # kind film: the Film's length; None: 20 s


class ExtendReq(BaseModel):
    seconds: float = 4  # seconds to add, 1 to 20
    prompt: str = ""  # what happens in the added seconds; empty keeps the source's own prompt
    seed: int = -1
    keep_last_frame: bool = False  # also save the longer video's last frame as a picture (the result's "final")


class ShareReq(BaseModel):
    app: str  # the App that may now read this Job


class PlaceReq(BaseModel):
    place: str  # where ComfyUI work runs from now on: "mac" or "rented"


class SoundReq(BaseModel):
    prompt: str = ""  # what should be heard ("rain on a tin roof, distant thunder"); empty leaves it to the picture
    seed: int = -1


class CollectionsReq(BaseModel):
    names: list[str]


class ElementReq(BaseModel):
    name: str
    kind: str  # character, location, prop
    image: str  # absolute path of an upload or a generated image


class ElementChange(BaseModel):
    """What to change on an Element; leave out what stays."""
    name: str | None = None
    kind: str | None = None  # character, location, prop
    image: str | None = None  # absolute path of an upload or a generated image


class CollectionRename(BaseModel):
    name: str  # the Collection as it is called now
    to: str  # its new name; an existing Collection's name merges the two


class FilmShotReq(BaseModel):
    scene: int  # 0-based
    shot: int  # 0-based
    action: str | None = None  # what happens in the Shot; unchanged when left out
    camera: str | None = None  # one of the Film's "cameras"
    seconds: int | None = None  # within the Film's "shot_seconds"


class FilmTakeReq(BaseModel):
    scene: int  # 0-based
    shot: int  # 0-based


class FilmExtendReq(FilmTakeReq):
    seconds: int = 2  # whole seconds to add, 1 to 20
    prompt: str = ""  # what happens in the added seconds; the Shot's own action when left out
