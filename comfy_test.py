"""Tests of the one module that talks to ComfyUI (studio/comfy.py), against a small ComfyUI of the test's own: it answers
the same HTTP and progress calls, holds its files in memory, and can be told to fail. So what Backlot sends and brings
home is checked with no model loaded and no disk shared: the address is the only thing the module is told.

Test mode in this Python (a state folder of its own); the real ComfyUI is never started or called.

Run on its own: uv run python comfy_test.py
"""
import asyncio
import json
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))

import checks  # noqa: E402
from checks import check  # noqa: E402

checks.own_state()  # before anything from studio is imported
import uvicorn  # noqa: E402
from fastapi import FastAPI, Request, WebSocket  # noqa: E402
from fastapi.responses import JSONResponse, Response  # noqa: E402

import comfyui  # noqa: E402
import config  # noqa: E402
from studio import comfy  # noqa: E402
from studio import jobs as store  # noqa: E402
from studio.jobs import jobs  # noqa: E402

PNG, MP4 = b"\x89PNG a picture", b"\x00\x00\x00\x18ftyp a clip"


class Fake:
    """A ComfyUI that makes nothing: it remembers what it was asked and answers as told by `mode`.
    ok: finishes with a file. no_output: finishes with none. error: a node fails. drop: it dies mid-run.
    blink: the connection drops and the work goes on. forgot: it drops and
    the work is no longer known. slow: it never finishes (until interrupted). lost: it finishes, but the file cannot be fetched. empty: the file is empty."""

    def __init__(self):
        self.mode, self.kind, self.asked, self.uploads, self.dead, self.done, self.count = "ok", "image", [], {}, False, {}, 0
        self.waiting = {}  # client id: the queue its socket reads prompt ids from
        self.models, self.nodes = {}, set()  # what it says it has: file names by model folder, and node names
        app = self.app = FastAPI()

        @app.get("/system_stats")
        def stats():
            return JSONResponse({}, 500) if self.dead else {"system": {}}

        @app.post("/upload/image")
        async def upload(request: Request):
            body = await request.body()
            name = body.split(b'filename="')[1].split(b'"')[0].decode()
            self.uploads[name] = body
            return {"name": name, "subfolder": ""}

        @app.post("/prompt")
        async def prompt(request: Request):
            body = await request.json()
            pid = f"p{self.count}"
            self.count += 1
            self.asked.append(("prompt", body["prompt"]))
            await self.waiting[body["client_id"]].put(pid)
            return {"prompt_id": pid}

        @app.get("/models/{folder}")
        def models(folder: str):
            return self.models.get(folder, [])

        @app.get("/object_info/{node}")
        def object_info(node: str):
            return {node: {}} if node in self.nodes else {}

        @app.get("/queue")
        def queue():
            return {"queue_running": [], "queue_pending": []}

        @app.post("/interrupt")
        def interrupt():
            self.asked.append(("interrupt", None))
            return {}

        @app.post("/free")
        def free():
            self.asked.append(("free", None))
            return {}

        @app.get("/history/{pid}")
        def history(pid: str):
            if pid not in self.done:
                return {}
            file = ({"filename": "studio_00001_.png", "subfolder": "", "type": "output"} if self.kind == "image"
                    else {"filename": "studio_abc_00001_.mp4", "subfolder": "wan", "type": "output"})
            outputs = {} if self.mode == "no_output" else {"9": {"images": [file]}}
            return {pid: {"status": {"completed": True, "status_str": "success"}, "outputs": outputs}}

        @app.get("/view")
        def view(filename: str, subfolder: str = "", type: str = "output"):
            self.asked.append(("view", (filename, subfolder, type)))
            if self.mode == "lost":
                return Response(status_code=404)
            return Response(b"" if self.mode == "empty" else PNG if filename.endswith(".png") else MP4)

        @app.websocket("/ws")
        async def ws(sock: WebSocket):
            await sock.accept()
            q = self.waiting[sock.query_params["clientId"]] = asyncio.Queue()
            try:
                pid = await q.get()
                for step in (1, 2):
                    await sock.send_text(json.dumps({"type": "progress", "data": {"prompt_id": pid, "node": "k", "value": step, "max": 2}}))
                    await asyncio.sleep(0.05)
                if self.mode == "error":
                    await sock.send_text(json.dumps({"type": "execution_error", "data": {"prompt_id": pid, "exception_message": "The node fell over. "}}))
                elif self.mode == "drop":
                    self.dead = True
                    await sock.close()
                elif self.mode in ("blink", "forgot"):  # only the connection goes: the work is finished, or no longer known
                    await sock.close()
                    if self.mode == "blink":
                        self.done[pid] = True
                elif self.mode == "slow":
                    while ("interrupt", None) not in self.asked:
                        await sock.send_text(json.dumps({"type": "status", "data": {}}))
                        await asyncio.sleep(0.05)
                else:
                    self.done[pid] = True
                    await sock.send_text(json.dumps({"type": "executing", "data": {"prompt_id": pid, "node": None}}))
                await asyncio.sleep(0.2)
            except Exception:  # noqa: BLE001 - the other side left
                pass

    def start(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.server = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=self.port, log_level="error"))
        threading.Thread(target=self.server.run, daemon=True).start()
        while not self.server.started:
            time.sleep(0.02)
        return f"http://127.0.0.1:{self.port}"

    def set(self, mode="ok", kind="image"):
        self.mode, self.kind, self.dead = mode, kind, False
        self.asked.clear()


def a_job(name):
    jobs[name] = {"id": name, "status": "running", "params": {}}
    return jobs[name]


def error_of(do):
    try:
        do()
    except Exception as e:  # noqa: BLE001 - the sentence is what is checked
        return str(e)
    return ""


def run():
    results, tmp = [], Path(tempfile.mkdtemp(prefix="backlot-comfy-test-"))
    fake = Fake()
    url = fake.start()
    cfg = {"comfyui": tmp / "no-comfyui", "comfyui_python": tmp / "no-python", "comfyui_port": 1, "models": tmp, "comfyui_url": url}
    engine = comfyui.ComfyUI(cfg, tmp / "state", enabled=True)
    comfy.use(engine)
    graph = {"9": {"class_type": "SaveImage", "inputs": {}}}

    # ---- a picture: sent, followed, brought home over HTTP
    job, steps = a_job("j-image"), []
    h = comfy.run(job, graph, lambda node, value, top: steps.append((node, value, top)))
    made = comfy.save(h, tmp / "home.png")
    results.append(check("comfy: a graph is sent as written and its steps are followed",
                         ("prompt", graph) in fake.asked and steps == [("k", 1, 2), ("k", 2, 2)] and job.get("comfy_prompt_id") == "p0", f"{fake.asked} {steps}"))
    results.append(check("comfy: the picture is fetched from ComfyUI by its name and written where asked, with nothing left beside it",
                         made.read_bytes() == PNG and ("view", ("studio_00001_.png", "", "output")) in fake.asked
                         and [f.name for f in tmp.iterdir() if f.is_file()] == ["home.png"], str(list(tmp.iterdir()))))
    results.append(check("comfy: it never starts or stops a ComfyUI it was given the address of",
                         engine.own is False and engine.proc is None and not (tmp / "state").exists()))

    # ---- a clip in a subfolder
    fake.set(kind="video")
    clip = comfy.save(comfy.run(a_job("j-video"), graph, lambda *a: None), tmp / "home.mp4")
    results.append(check("comfy: a clip is fetched from the subfolder ComfyUI saved it in",
                         clip.read_bytes() == MP4 and ("view", ("studio_abc_00001_.mp4", "wan", "output")) in fake.asked, str(fake.asked)))
    results.append(check("comfy: asked for a picture when only a clip was made, it says none was made",
                         error_of(lambda: comfy.save(comfy.run(a_job("j-wrong"), graph, lambda *a: None), tmp / "x.png")) == "ComfyUI finished without an image."))

    # ---- handing it a picture
    (tmp / "ref.png").write_bytes(PNG)
    name = comfy.upload(tmp / "ref.png")
    results.append(check("comfy: a picture is handed over through the API, and the name to load it by comes back",
                         name.startswith("studio_ref_") and name.endswith(".png") and PNG in fake.uploads.get(name, b""), name))

    # ---- when it goes wrong
    fake.set("no_output")
    results.append(check("comfy: a graph that finishes with no file fails with a sentence",
                         error_of(lambda: comfy.save(comfy.run(a_job("j-none"), graph, lambda *a: None), tmp / "none.png")) == "ComfyUI finished without an image."))
    for mode, what in (("lost", "cannot be fetched"), ("empty", "comes back empty")):
        fake.set(mode)
        said = error_of(lambda: comfy.save(comfy.run(a_job("j-" + mode), graph, lambda *a: None), tmp / f"{mode}.png"))
        results.append(check(f"comfy: a file that {what} fails saying where it was asked for, and leaves no half file",
                             said.startswith("ComfyUI made an image, but it could not be fetched from " + url)
                             and not (tmp / f"{mode}.png").exists() and not (tmp / f"{mode}.png.part").exists(), said))
    fake.set("error")
    said = error_of(lambda: comfy.run(a_job("j-error"), graph, lambda *a: None))
    results.append(check("comfy: a node's own error is the Job's error", said == "The node fell over.", said))
    fake.set("drop")
    comfy.make_room("flux")
    said = error_of(lambda: comfy.run(a_job("j-drop"), graph, lambda *a: None))
    results.append(check("comfy: when ComfyUI dies mid-run the error says so in plain words, and nothing counts as loaded",
                         said == comfy.GONE and comfy._held["mac"] is None, said))

    # ---- stopping
    fake.set("slow")
    job = a_job("j-cancel")
    threading.Timer(0.3, lambda: job.update(cancel=True)).start()
    said = error_of(lambda: comfy.run(job, graph, lambda *a: None))
    results.append(check("comfy: a cancelled Job stops ComfyUI and ends as cancelled", said == "Cancelled" and ("interrupt", None) in fake.asked, f"{said} {fake.asked}"))

    # ---- memory between Models
    fake.set()
    comfy.use(engine)
    comfy.make_room("flux"), comfy.make_room("flux")
    same = ("free", None) not in fake.asked
    comfy.make_room("wan")
    results.append(check("comfy: ComfyUI is asked to unload before a different Model, and not between Jobs for the same one",
                         same and fake.asked.count(("free", None)) == 1, str(fake.asked)))

    # ---- memory once there is nothing left to make
    asked, limit, wait_id = lambda: fake.asked.count(("free", None)), comfy.REST_MINUTES * 60, "j-rest"
    fake.set()
    comfy.make_room("wan")
    start = comfy._worked["at"]
    others = comfy.rest(start + limit + 1)  # this one is at an address: someone else runs it
    engine.own = True
    early = comfy.rest(start + limit - 1)
    store.current["id"] = wait_id
    running = comfy.rest(start + limit + 1)
    store.current["id"] = None
    after = comfy.rest(start + limit + 2)  # the Job has only just ended: the minutes count from there
    a_job(wait_id)
    store.queue.append(wait_id)
    waiting = comfy.rest(start + 3 * limit)
    store.queue.remove(wait_id)
    none = asked()
    let_go = comfy.rest(start + 4 * limit + 1)
    again = comfy.rest(start + 9 * limit)
    engine.own = False
    results.append(check("comfy: the Model is let go after some minutes with nothing to make, once, and never while a Job runs or waits",
                         (others, early, running, after, waiting, none) == (False, False, False, False, False, 0)
                         and let_go and not again and asked() == 1 and comfy._held["mac"] is None,
                         str((others, early, running, after, waiting, none, let_go, again, asked()))))

    # ---- a ComfyUI Backlot started: its own copy is cleared once the file is home
    engine.own, engine.output = True, tmp / "scratch"
    engine.output.mkdir()
    (engine.output / "studio_00001_.png").write_bytes(PNG)
    comfy.save(comfy.run(a_job("j-own"), graph, lambda *a: None), tmp / "own.png")
    results.append(check("comfy: the copy in the folder Backlot gave its own ComfyUI is cleared once the file is home",
                         (tmp / "own.png").read_bytes() == PNG and not (engine.output / "studio_00001_.png").exists()))

    # ---- an address that does not answer
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        spare = s.getsockname()[1]
    away = comfyui.ComfyUI(dict(cfg, comfyui_url=f"http://127.0.0.1:{spare}"), tmp / "state2", enabled=True)
    said = error_of(lambda: away.ensure(timeout=1))
    results.append(check("comfy: a ComfyUI at a given address that does not answer is not started: the error names the setting",
                         "comfyui_url" in said and f"http://127.0.0.1:{spare}" in said and away.proc is None and not (tmp / "state2").exists(), said))

    # ---- the setting
    own = comfyui.ComfyUI(dict(cfg, comfyui_url="", comfyui_port=8190), tmp / "state3", enabled=False)
    far = comfyui.ComfyUI(dict(cfg, comfyui_url="https://gpu.example:8443"), tmp / "state3", enabled=False)
    results.append(check("comfy: with no address Backlot's own ComfyUI is used, on its port, writing to a folder of its own",
                         own.own and own.url == "http://127.0.0.1:8190" and own.ws_url == "ws://127.0.0.1:8190/ws"
                         and "--output-directory" in own.command() and str(tmp / "state3" / "output") in own.command()))
    results.append(check("comfy: an https address is followed over a secure socket", far.ws_url == "wss://gpu.example:8443/ws", far.ws_url))
    (tmp / "config.json").write_text(json.dumps({"comfyui_url": " http://127.0.0.1:8191/ "}))
    loaded, fresh = config.load(tmp / "config.json", write=False), config.load(tmp / "none.json", write=False)
    results.append(check("comfy: the address is read from the config as written, without a slash at its end, and is empty unless set",
                         loaded["comfyui_url"] == "http://127.0.0.1:8191" and fresh["comfyui_url"] == "" and fresh["comfyui_port"] == 8190,
                         f"{loaded['comfyui_url']!r} {fresh['comfyui_url']!r}"))
    fake.server.should_exit = True
    seen = {"outputs": {"drive": {"images": [{"filename": "studio_ref_1.mp4", "subfolder": "", "type": "input"}]},
                        "save": {"images": [{"filename": "studio_1_00001_.mp4", "subfolder": "animate", "type": "output"}]}}}
    results.append(check("comfy: the video a graph was given, which its loader reports as a preview, is never taken for what it made",
                         comfy.made(seen, ".mp4")["filename"] == "studio_1_00001_.mp4"
                         and comfy.made({"outputs": {"drive": seen["outputs"]["drive"]}}, ".mp4") is None))
    return results


if __name__ == "__main__":
    checks.main(run)
