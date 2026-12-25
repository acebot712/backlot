"""Compare image models on your own prompts: every prompt is drawn by every model with the same seed, size and quality,
and the pictures are laid side by side in one page for you to judge.

Run: python3 compare_models.py my-prompts.txt
     python3 compare_models.py my-prompts.txt --models anima,noobai --seed 7 --size 9:16 --quality fast
     python3 compare_models.py my-prompts.txt --without flux

The prompts file has one prompt per line; blank lines and lines starting with # are skipped. Backlot must be running.
The Jobs go through Backlot's queue like any others and show there as one Workflow. One model is queued at a time,
photorealistic models first, so each model loads once. Run it again later with the same settings and it draws only what
is missing: prompts you added to the file, models that are new, pictures that failed (it remembers the rest in a .json
file beside the page). A model left out with --without stays out of that comparison until it is named with --models.
If a file with the page's name ending .verdict.json sits beside it, the page ends with a Verdict table: who to keep.

Video models are compared with --video, after the image comparison of the same prompts file: every prompt's picture
from that comparison becomes the start frame of its clips, or the reference picture for a model that takes one, and the
clips go on a second page (the prompts file's name with -video.html):
     python3 compare_models.py my-prompts.txt --video --without ltx The page is written next to the prompts file (or to --out)
opens in your browser, and fills in by itself as pictures finish. It shows the pictures from the running Backlot, so open it while
Backlot is running. The prompts are written into the page: keep both files out of anything you publish.

Uses only Python's standard library and Backlot's HTTP API (docs/api.md).
"""
import argparse
import hashlib
import html
import json
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

MOST = 200  # the most Jobs one Workflow can hold
# What to expect from each model before looking, out of 5: (picture quality, explicit range). Guesses from each model's
# training data and its own page, shown under its name so the marks can be read against them. Not measurements.
EXPECTED = {"flux": (5, 1), "realvis": (4, 2), "fineporn": (5, 5), "noobai": (3, 5), "wai": (4, 5), "obsession": (5, 4)}


def call(base, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def read_prompts(path):
    lines = (line.strip() for line in Path(path).read_text(encoding="utf-8").splitlines())
    # a line that is only a web address is a note to yourself, never a prompt
    return [line for line in lines if line and not line.startswith(("#", "http://", "https://"))]


STYLES = {"anime": "Anime", "photos": "Photoreal"}  # what a model draws (its "can" in /api/options) -> its label


def style_of(model):
    """What a model is meant for: Anime, Photoreal, or Any style for one that draws every Look; a video model is Video."""
    if "sound" in (model.get("can") or {}):  # only a video model says whether it has sound
        return "Video"
    return STYLES.get((model.get("can") or {}).get("draws"), "Any style")


def by_style(models):
    """Models of one style side by side, so like is compared with like."""
    order = ["Photoreal", "Anime", "Any style", "Video"]  # photorealistic models are drawn, and shown, first
    return sorted(models, key=lambda m: order.index(style_of(m)))


def row_key(prompt):
    """A short name for a prompt that stays the same when prompts are added or moved, so marks stay with their row."""
    return hashlib.sha1(prompt.encode("utf-8")).hexdigest()[:10]


def page(title, prompts, models, cells, base, left=0, run="", verdict=None):
    """The comparison as one HTML page: a row for each prompt, a column for each model. The Creator can mark the picture
    they like most in each row; the marks are kept by the browser for this run, and each column shows its count."""
    def expected(model):
        q, x = EXPECTED.get(model, (None, None))
        return f"<div class=\"e\">expected: quality {q}/5, explicit range {x}/5</div>" if q else ""
    head = "".join(f"<th>{html.escape(m['name'])}<div class=\"s s{style_of(m)[:2]}\">{style_of(m)}</div>{expected(m['id'])}"
                   f"<div class=\"n\" data-count=\"{html.escape(m['id'])}\"></div></th>" for m in models)
    rows = []
    for i, prompt in enumerate(prompts):
        tds = []
        for m in models:
            c = cells.get((m["id"], i), {})
            if c.get("file"):
                clip = c["file"].endswith(".mp4")
                src = html.escape(f"{base}/files/{'videos' if clip else 'images'}/{c['file']}")
                shown = f"<video src=\"{src}\" controls loop preload=\"metadata\"></video>" if clip else f"<a href=\"{src}\"><img src=\"{src}\"></a>"
                body = (f"{shown}<div class=\"t\">{c['seconds']:.0f} s "
                        f"<button data-row=\"{row_key(prompt)}|{style_of(m)}\" data-model=\"{html.escape(m['id'])}\">Mark as best {style_of(m).lower()}</button></div>")
            else:
                body = f"<div class=\"t\">{html.escape(c.get('note', 'waiting'))}</div>"
            tds.append(f"<td>{body}</td>")
        rows.append(f"<tr><th class=\"p\">{i + 1}. {html.escape(prompt)}</th>{''.join(tds)}</tr>")
    # A verdict file beside the page (same name, ending .verdict.json) adds a Verdict table at the bottom: who to keep, from
    # the marks and from the notes in that file. "notes": model id -> a sentence about it; "always": model id -> why it is
    # kept whatever the marks say; "others": models not on the page, each with "name", "style" and "why" it goes; "summary":
    # paragraphs shown above the table.
    verdict = verdict or {}
    closing = ("<h2>Verdict</h2>" + "".join(f"<p>{html.escape(p)}</p>" for p in verdict.get("summary", []))
               + "<table id=\"verdict\"></table>") if verdict else ""
    # while pictures are still being made the page reloads itself (the script at the end, which keeps the scroll position)
    again = f"<p>{left} still to come. This page updates by itself.</p>" if left else ""
    return f"""<!doctype html><meta charset="utf-8"><title>{html.escape(title)}</title>
<style>body{{font:14px system-ui;background:#111;color:#ddd;margin:16px}}table{{border-collapse:collapse}}
h1{{font-size:28px;margin:0 0 12px 0}}h2{{font-size:21px;margin:32px 0 8px 0}}
th,td{{border:1px solid #333;padding:6px;vertical-align:top;color:#ddd;background:#111}}th.p{{max-width:260px;text-align:left;font-weight:400}}
img,video{{max-width:420px;max-height:420px;display:block}}.t{{color:#bbb;padding-top:4px}}a{{color:#9cf}}
button{{font:inherit;margin-left:8px;padding:2px 8px;background:#222;color:#ddd;border:1px solid #666;border-radius:4px;cursor:pointer}}
td.best{{outline:3px solid #fc3;outline-offset:-3px}}td.best button{{background:#fc3;color:#111;border-color:#fc3}}
.n{{font-weight:400;color:#fc3;min-height:1.2em}}.e{{font-weight:400;color:#bbb}}
.s{{display:inline-block;margin:4px 0;padding:1px 8px;border-radius:10px;font-weight:600;color:#111;background:#ddd}}
.sAn{{background:#f9a8d4}}.sPh{{background:#93c5fd}}
#sum p{{margin:4px 0;color:#fc3}}#copy{{margin:6px 0 12px 0}}
#verdict{{margin-top:8px}}#verdict td.p{{max-width:720px}}td.vKeep{{color:#86efac;font-weight:600}}td.vRemove{{color:#fca5a5;font-weight:600}}</style>
<h1>{html.escape(title)}</h1>{again}<p>Each model is labelled with the style it is meant for, and models of one style sit side by side. In each row, mark the best picture of each style: compare anime with anime and photoreal with photoreal. Your marks stay in this browser. The expected scores under each model are guesses made before the test, not results.</p>
<div id="sum"></div><button id="copy">Copy results</button>
<table><tr><th>Prompt</th>{head}</tr>{''.join(rows)}</table>
{closing}
<script>
const VERDICT = {json.dumps(verdict)};
const MODELS = {json.dumps([{"id": m["id"], "name": m["name"], "style": style_of(m)} for m in models])}, ROWS = {len(prompts)};
const KEY = "backlot-compare:" + {json.dumps(run)}, marks = JSON.parse(localStorage.getItem(KEY) || "{{}}");
// marks made when rows were numbered move to the row's own name, so adding prompts does not shift them
const NAMES = {json.dumps([row_key(p) for p in prompts])};
Object.keys(marks).filter(k => /^[0-9]+[|]/.test(k)).forEach(k => {{
  const [i, style] = k.split("|");
  if (NAMES[i]) marks[NAMES[i] + "|" + style] = marks[k];
  delete marks[k];
}});
// a mark for a model that is no longer on the page is not counted
const HERE = new Set(MODELS.map(m => m.id));
function show() {{
  const counts = {{}};
  document.querySelectorAll("button[data-row]").forEach(b => {{
    const on = marks[b.dataset.row] === b.dataset.model;
    b.closest("td").classList.toggle("best", on);
    b.textContent = on ? "Best (click to clear)" : "Mark as best " + b.dataset.row.split("|")[1].toLowerCase();
  }});
  Object.entries(marks).forEach(([k, m]) => {{ if (HERE.has(m) && NAMES.includes(k.split("|")[0])) counts[m] = (counts[m] || 0) + 1; }});
  // the standing in each style: its models by marks, most first
  const lines = [...new Set(MODELS.map(m => m.style))].map(style => {{
    const ms = MODELS.filter(m => m.style === style).sort((a, b) => (counts[b.id] || 0) - (counts[a.id] || 0));
    const marked = ms.reduce((n, m) => n + (counts[m.id] || 0), 0);
    return style + " (" + marked + " of " + ROWS + " rows marked): " + ms.map(m => m.name + " " + (counts[m.id] || 0)).join(", ");
  }});
  document.getElementById("sum").innerHTML = lines.map(l => "<p>" + l.replace(/[&<>]/g, c => "&#" + c.charCodeAt(0) + ";") + "</p>").join("");
  document.getElementById("copy").onclick = () => navigator.clipboard.writeText(lines.join("\\n")).then(
    () => document.getElementById("copy").textContent = "Copied", () => prompt("Copy this:", lines.join(" | ")));
  // The verdict: in each style the model with the most marks is kept, and a runner-up with at least two thirds of the
  // winner's marks too; the rest go. A model the verdict file says is always kept is kept whatever its marks.
  const table = document.getElementById("verdict"), told = [];
  if (table) {{
    const esc = t => String(t).replace(/[&<>]/g, c => "&#" + c.charCodeAt(0) + ";");
    const out = [];
    [...new Set(MODELS.map(m => m.style))].forEach(style => {{
      const ms = MODELS.filter(m => m.style === style).sort((a, b) => (counts[b.id] || 0) - (counts[a.id] || 0));
      const top = counts[ms[0].id] || 0;
      ms.forEach((m, i) => {{
        const c = counts[m.id] || 0, always = (VERDICT.always || {{}})[m.id];
        const keep = always || (top > 0 && (i === 0 || (i === 1 && c * 3 >= top * 2)));
        const why = always || (top === 0 ? "No marks yet in this style." : i === 0 ? "Most marks in its style."
          : keep ? "Close second: it won rows the leader lost." : c ? "Behind the leaders in its style." : "No marks.");
        out.push([m.name, style, c, keep ? "Keep" : "Remove", why + " " + ((VERDICT.notes || {{}})[m.id] || "")]);
      }});
    }});
    (VERDICT.others || []).forEach(o => out.push([o.name, o.style, "", (VERDICT.always || {{}})[o.id] ? "Keep" : "Remove", o.why]));
    table.innerHTML = "<tr><th>Model</th><th>Style</th><th>Marks</th><th>Verdict</th><th class='p'>Why</th></tr>" + out.map(r =>
      "<tr><th>" + esc(r[0]) + "</th><td>" + esc(r[1]) + "</td><td>" + r[2] + "</td><td class='v" + r[3] + "'>" + r[3] + "</td><td class='p'>" + esc(r[4]) + "</td></tr>").join("");
    out.forEach(r => told.push(r[3] + ": " + r[0]));
  }}
  if (told.length) lines.push("Verdict: " + told.join(", "));
  document.querySelectorAll("[data-count]").forEach(n => {{
    const c = counts[n.dataset.count] || 0;
    n.textContent = c ? c + (c === 1 ? " mark" : " marks") : "";
  }});
}}
document.addEventListener("click", e => {{
  const b = e.target.closest("button[data-row]");
  if (!b) return;
  if (marks[b.dataset.row] === b.dataset.model) delete marks[b.dataset.row]; else marks[b.dataset.row] = b.dataset.model;
  localStorage.setItem(KEY, JSON.stringify(marks));
  show();
}});
show();
// Reloading must not move the page: remember how far down the Creator is, and go back there once the pictures are in.
history.scrollRestoration = "manual";
const AT = KEY + ":scroll", back = () => scrollTo(0, +(sessionStorage.getItem(AT) || 0));
back();
addEventListener("load", () => {{ back(); addEventListener("scroll", () => sessionStorage.setItem(AT, scrollY)); }});
if ({left}) setTimeout(() => location.reload(), 10000);
</script>"""


def main():
    ap = argparse.ArgumentParser(description="Draw every prompt with every image model and lay the pictures side by side.")
    ap.add_argument("prompts", help="a text file with one prompt per line")
    ap.add_argument("--models", help="model ids separated by commas (default: every installed image model)")
    ap.add_argument("--without", default="", help="model ids to leave out, separated by commas (for example: flux)")
    ap.add_argument("--seed", type=int, default=1, help="the seed every picture uses (default 1)")
    ap.add_argument("--size", default="1:1", help="aspect ratio (default 1:1)")
    ap.add_argument("--quality", default="fast", choices=["draft", "fast", "max"])
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--out", help="the page to write (default: the prompts file with .html)")
    ap.add_argument("--no-open", action="store_true", help="do not open the page in the browser")
    ap.add_argument("--page-only", action="store_true", help="write the page again from what is already drawn; draw nothing")
    ap.add_argument("--limit", type=int, default=0, help="use only the first N prompts of the file (clips are slow)")
    ap.add_argument("--video", action="store_true", help="compare the video models: each prompt's picture from the image "
                    "comparison becomes the start frame, or the reference for a model that takes one")
    ap.add_argument("--frames-from", default="", help="with --video: the image model whose pictures are used (default: "
                    "the first model in the image comparison that has a picture for every prompt)")
    ap.add_argument("--frames-dir", default="", help="with --video: the folder those pictures are in (default: Backlot's own)")
    ap.add_argument("--seconds", default="3", help="with --video: the length of each clip (default 3)")
    ap.add_argument("--res", default="320p", help="with --video: the clip size (default 320p, the Draft size)")
    ap.add_argument("--video-quality", default="draft", choices=["draft", "final"], help="with --video (default draft)")
    a = ap.parse_args()

    base = f"http://127.0.0.1:{a.port}"
    if not Path(a.prompts).is_file():
        sys.exit(f"There is no file named {a.prompts} here. Make a text file with one prompt per line and give its name.")
    prompts = read_prompts(a.prompts)
    if not prompts:
        sys.exit("No prompts in that file.")
    if a.limit > 0:
        prompts = prompts[:a.limit]
    try:
        offered = call(base, "/api/options")["video_models" if a.video else "image_models"]
    except (urllib.error.URLError, OSError):
        sys.exit(f"Backlot is not answering on port {a.port}. Start it with: backlot")
    by_id = {m["id"]: m for m in offered}
    wanted = [s.strip() for s in a.models.split(",")] if a.models else [m["id"] for m in offered if m["installed"]]
    wanted = [m for m in wanted if m not in {s.strip() for s in a.without.split(",")}]
    unknown = [m for m in wanted if m not in by_id]
    absent = [m for m in wanted if m in by_id and not by_id[m]["installed"]]
    if unknown or absent:
        sys.exit(f"Not available: {', '.join(unknown + absent)}. Installed image models: "
                 f"{', '.join(m['id'] for m in offered if m['installed'])}")
    models = by_style([by_id[m] for m in wanted])
    if len(prompts) * len(models) > MOST:
        sys.exit(f"That is {len(prompts) * len(models)} pictures; one comparison holds at most {MOST}. Use fewer prompts or models.")

    stem = Path(a.prompts).with_suffix("")
    out = Path(a.out) if a.out else Path(f"{stem}-video.html") if a.video else Path(f"{stem}.html")
    # A video comparison starts each clip from that prompt's picture in the image comparison (its memory file).
    frames = {}
    if a.video:
        try:
            drawn_by = json.loads(Path(f"{stem}.json").read_text(encoding="utf-8")).get("pictures") or {}
        except (OSError, ValueError):
            drawn_by = {}
        have = {m: {p: c["file"] for p, c in cells.items() if c.get("file")} for m, cells in drawn_by.items()}
        source = a.frames_from or next((m for m, got in have.items() if all(p in got for p in prompts)), "")
        if source not in have:
            sys.exit("A video comparison needs the pictures of an image comparison of the same prompts file. Run this "
                     "without --video first" + (f", or name another model than {a.frames_from} with --frames-from." if a.frames_from else "."))
        try:  # where Backlot keeps its pictures (config.json beside this script, else the default folder)
            images = json.loads((Path(__file__).resolve().parent / "config.json").read_text(encoding="utf-8")).get("images", "library/images")
        except (OSError, ValueError):
            images = "library/images"
        images = Path(a.frames_dir).resolve() if a.frames_dir else (Path(__file__).resolve().parent / images).resolve()
        frames = {p: str(images / name) for p, name in have[source].items()}
    # What earlier runs with the same settings drew is kept, by model and by prompt, in a file beside the page. So a later
    # run draws only what is missing: new prompts, new models, and pictures that failed.
    memory = out.with_suffix(".json")
    settings = ({"seed": a.seed, "size": a.size, "quality": a.video_quality, "seconds": a.seconds, "res": a.res}
                if a.video else {"seed": a.seed, "size": a.size, "quality": a.quality})
    kept = {}
    if memory.is_file():
        try:
            kept = json.loads(memory.read_text(encoding="utf-8"))
        except ValueError:
            kept = {}
    if {k: kept.get(k) for k in settings} != settings:
        kept = {}
    run = kept.get("run") or f"compare-{int(time.time())}"
    pictures = kept.get("pictures") or {}  # model id -> prompt -> its cell
    for key, cell in (kept.get("cells") or {}).items():  # the first layout of this file: cells by "model|row number"
        model, i = key.split("|", 1)
        if int(i) < len(kept.get("prompts", [])):
            pictures.setdefault(model, {})[kept["prompts"][int(i)]] = cell
    # Models left out once stay out of this comparison until they are named with --models again.
    named = {s.strip() for s in (a.models or "").split(",")}
    left_out = (set(kept.get("without", [])) | {s.strip() for s in a.without.split(",") if s.strip()}) - named
    models = [m for m in models if m["id"] not in left_out]
    shown = by_style([by_id[m] for m in pictures if m in by_id and m not in left_out and m not in {x["id"] for x in models}] + models)

    def settled_cell(model, prompt):
        cell = pictures.get(model, {}).get(prompt, {})
        return "file" in cell or cell.get("note", "").startswith("refused")

    todo = [(m, [i for i, p in enumerate(prompts) if not settled_cell(m["id"], p)]) for m in models]
    try:  # optional: the notes that end the page with a Verdict table (see page())
        verdict = json.loads(out.with_suffix(".verdict.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        verdict = None
    todo = [] if a.page_only else [(m, rows) for m, rows in todo if rows]  # photorealistic models first (by_style)
    title = f"{Path(a.prompts).stem}: {len(prompts)} prompts, {len(shown)} models, seed {a.seed}"
    total = sum(len(rows) for _, rows in todo)
    settled = 0

    def save(left):
        cells = {(m["id"], i): pictures.get(m["id"], {}).get(p, {}) for m in shown for i, p in enumerate(prompts)}
        cells = {k: v for k, v in cells.items() if v}
        out.write_text(page(title, prompts, shown, cells, base, left, run, verdict), encoding="utf-8")
        memory.write_text(json.dumps({**settings, "run": run, "without": sorted(left_out), "pictures": pictures}), encoding="utf-8")

    save(total)
    print(f"{total} {'clips' if a.video else 'pictures'} to make with {len(todo)} models, {len(shown)} models on the page. Page: {out.resolve()}")
    if not a.no_open:
        webbrowser.open(out.resolve().as_uri())
    # One model at a time, so the order here is the order they are drawn in whatever else the queue holds.
    for m, rows in todo:
        waiting = {}
        for i in rows:
            body = {"prompt": prompts[i], "model": m["id"], "seed": a.seed, "size": a.size, "quality": a.quality,
                    "workflow": {"id": run, "name": f"Compare {Path(a.prompts).stem}"[:80], "step": f"{m['name']} {i + 1}"[:80],
                                 "group": m["name"][:80]}}
            if a.video:
                body.update(quality=a.video_quality, seconds=a.seconds, res=a.res)
                picture, can = frames.get(prompts[i]), m.get("can") or {}
                if picture and can.get("start"):
                    body["image"] = picture  # the clip begins on the picture
                elif picture and can.get("look"):
                    body["look_image"] = picture  # the clip is made to match the picture
            try:
                waiting[call(base, "/api/video" if a.video else "/api/image", body)[0]["id"]] = i
            except urllib.error.HTTPError as e:  # this model does not take this prompt or setting: say why in its cell
                try:
                    why = json.loads(e.read()).get("detail", "")
                except ValueError:
                    why = ""
                pictures.setdefault(m["id"], {})[prompts[i]] = {"note": f"refused: {why}" if why else f"refused ({e.code})"}
                settled += 1
        save(total - settled)
        while waiting:
            time.sleep(2)
            for job_id in list(waiting):
                j = call(base, f"/api/jobs/{job_id}")
                j = j.get("job", j)
                if j.get("status") not in ("done", "failed", "cancelled"):
                    continue
                i = waiting.pop(job_id)
                if j["status"] == "done" and (j.get("result") or {}).get("file"):
                    cell = {"file": j["result"]["file"], "seconds": (j.get("finished") or 0) - (j.get("started") or 0)}
                else:
                    cell = {"note": f"{j['status']}: {j.get('error') or ''}".rstrip(": ")}
                pictures.setdefault(m["id"], {})[prompts[i]] = cell
                settled += 1
                save(total - settled)
                print(f"{settled}/{total} {m['name']}, prompt {i + 1}: {j['status']}")
    print(f"Done. Open {out.resolve()}")


if __name__ == "__main__":
    main()
