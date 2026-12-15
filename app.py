"""OG SIDEX Clipper - Local Web UI Server: http://127.0.0.1:7860"""
import importlib.util
import json
import mimetypes
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import webbrowser
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

import editor
import og_cidex_studio as engine

BASE = engine.BASE_DIR
PORT = int(os.environ.get("CLIPPER_PORT", "7860"))
PREVIEW = BASE / "preview.jpg"
LOCK = threading.Lock()
JOB = {
    "proc": None, "running": False, "id": 0, "mode": "", "stage": "", "text": "", "pct": None,
    "error": "", "hint": "", "note": "", "done": False, "stopped": False, "log": deque(maxlen=300), "clips": [],
}

HINTS = [
    (r"Sign in to confirm|not a bot", "YouTube requested bot verification. Wait a bit or restart your network, then retry."),
    (r"HTTP Error 403|Requested format is not available|nsig|JS challenge", "Run update.bat to update yt-dlp, then try again."),
    (r"Private video|members-only|Video unavailable|removed", "This video is private, removed, or members-only. Try another URL."),
    (r"Unable to download|getaddrinfo|timed out|Connection", "Check your internet connection and click Start again. Downloaded files are cached."),
    (r"No space left|not enough space", "Your disk is full. Free up storage space and retry."),
    (r"MemoryError|mkl_malloc|out of memory", "Low RAM. Choose 'base' or 'tiny' caption model and close heavy apps."),
    (r"ffmpeg was not found|ffprobe|ffmpeg is not installed", "Run setup.bat, then close all windows and reopen run_web.bat."),
    (r"No module named", "Run setup.bat again to install missing Python dependencies."),
]


def find_hint(text: str) -> str:
    return next((hint for pattern, hint in HINTS if re.search(pattern, text, re.I)),
                "Open 'View Logs' below and share the last lines if the issue persists.")


def health() -> list[dict]:
    def item(name, ok, fix, needed=True):
        return {"name": name, "ok": bool(ok), "fix": fix, "needed": needed}

    pack = Path(engine.load_config().get("pack") or engine.DEFAULT_PACK_DIR)
    free = shutil.disk_usage(BASE).free / 1e9
    return [
        item("FFmpeg", shutil.which("ffmpeg") and shutil.which("ffprobe"), "Run setup.bat"),
        item("yt-dlp", importlib.util.find_spec("yt_dlp"), "Run setup.bat"),
        item("Whisper AI", importlib.util.find_spec("faster_whisper"), "Run setup.bat"),
        item("Deno (YouTube JS)", shutil.which("deno"), "Run setup.bat"),
        item(f"Disk {free:.0f} GB free", free > 3, "Free at least 3 GB"),
        item("Editing Pack", pack.is_dir(), "Folder missing: clips will render without custom SFX/music", False),
    ]


def list_clips() -> list[dict]:
    out = []
    for p in engine.CLIPS_ROOT.glob("*/04_final_clips/OG_SIDEX_Clip_*.mp4"):
        try:
            meta = json.loads(p.with_suffix(".json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
        out.append({
            "file": p.relative_to(engine.CLIPS_ROOT).as_posix(),
            "name": p.name,
            "hook": meta.get("hook", ""),
            "time": meta.get("time", ""),
            "why": meta.get("why", []),
            "quality_score": meta.get("quality_score"),
            "audit": meta.get("audit", {}),
            "style_label": meta.get("style_label", ""),
            "layout": meta.get("layout", ""),
            "fps": meta.get("fps"),
            "paced_duration": meta.get("paced_duration"),
            "jump_cuts": meta.get("jump_cuts", 0),
            "feedback": meta.get("feedback"),
            "made": p.stat().st_mtime,
        })
    return sorted(out, key=lambda c: -c["made"])[:60]


def watch(proc: subprocess.Popen) -> None:
    for raw in proc.stdout:
        line = raw.rstrip()
        with LOCK:
            if line.startswith("@@"):
                try:
                    ev = json.loads(line[2:])
                except ValueError:
                    continue
                kind = ev["kind"]
                if kind == "stage":
                    JOB.update(stage=ev["name"], text=ev["text"], pct=None)
                elif kind == "progress":
                    JOB["pct"] = ev["pct"]
                elif kind == "clip":
                    JOB["clips"].append(ev["file"])
                elif kind == "note":
                    JOB["note"] = ev["text"]
                elif kind == "error":
                    JOB["error"] = ev["text"]
                elif kind == "done":
                    JOB["done"] = True
            elif line:
                JOB["log"].append(line)
    code = proc.wait()
    with LOCK:
        if JOB["proc"] is not proc:
            return
        JOB["running"] = False
        if code and not JOB["error"] and not JOB["stopped"]:
            JOB["error"] = f"Process stopped unexpectedly (exit code {code})."
        if JOB["error"]:
            JOB["hint"] = find_hint(JOB["error"] + "\n" + "\n".join(list(JOB["log"])[-25:]))


def start_job(opts: dict) -> str:
    if not re.match(r"https?://\S+$", str(opts.get("url", "")).strip()):
        return "Please enter a valid YouTube/stream URL starting with https://."
    ref_url = str(opts.get("ref_url", "")).strip()
    if ref_url and not re.match(r"https?://\S+$", ref_url):
        return "Reference Inspiration URL must start with https:// (or leave it blank)."
    with LOCK:
        if JOB["running"]:
            return "A job is already running."
        job_file = BASE / "_job.json"
        job_file.write_text(json.dumps(opts), encoding="utf-8")
        PREVIEW.unlink(missing_ok=True)
        model = opts.get("model") if opts.get("model") in ("tiny", "base", "small", "medium") else "small"
        env = dict(
            os.environ,
            PYTHONIOENCODING="utf-8",
            PYTHONUNBUFFERED="1",
            CLIPPER_PREVIEW=str(PREVIEW),
            WHISPER_MODEL=model,
        )
        group = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
        proc = subprocess.Popen(
            [sys.executable, "-u", str(BASE / "og_cidex_studio.py"), "--job", str(job_file)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            encoding="utf-8",
            errors="replace",
            env=env,
            cwd=BASE,
            **group,
        )
        JOB.update(
            proc=proc, running=True, id=JOB["id"] + 1, mode=opts.get("mode", "clips"),
            stage="info", text="Starting up", pct=None, error="", hint="", note="",
            done=False, stopped=False, clips=[],
        )
        JOB["log"].clear()
    threading.Thread(target=watch, args=(proc,), daemon=True).start()
    return ""


def stop_job() -> None:
    with LOCK:
        proc = JOB["proc"]
        if not JOB["running"]:
            return
        JOB["stopped"] = True
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    else:
        os.killpg(proc.pid, signal.SIGTERM)


def handle_feedback(body: dict) -> dict:
    rel = str(body.get("file", "")).strip()
    rating = str(body.get("rating", "")).strip()
    tags = body.get("tags") or []
    note = str(body.get("note", "")).strip()
    if rating not in ("like", "dislike"):
        return {"error": "Invalid rating"}
    target = (engine.CLIPS_ROOT / rel).resolve()
    if engine.CLIPS_ROOT.resolve() not in target.parents or not target.exists():
        return {"error": "Clip not found"}

    meta_path = target.with_suffix(".json")
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = {}
    meta["feedback"] = {"rating": rating, "tags": tags, "note": note}
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    brain = editor.BrainMemory(engine.CLIPS_ROOT)
    summary = brain.record_feedback(rating, tags, meta.get("used_assets", []), note)
    return {"error": "", "brain": summary}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def local_only(self) -> bool:
        if self.headers.get("Host") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}"):
            return True
        self.send_error(403)
        return False

    def send_json(self, data, code=200):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path: Path, download=False):
        try:
            data = path.read_bytes()
        except OSError:
            return self.send_error(404)
        start, end, code = 0, len(data) - 1, 200
        m = re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range", ""))
        if m and any(m.groups()):
            if m[1]:
                start, end = int(m[1]), min(int(m[2] or end), end)
            else:
                start = max(0, len(data) - int(m[2]))
            if start > end:
                return self.send_error(416)
            code = 206
        self.send_response(code)
        self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{path.name}"')
        self.end_headers()
        self.wfile.write(data[start:end + 1])

    def do_GET(self):
        if not self.local_only():
            return
        url = urlsplit(self.path)
        path = unquote(url.path)
        try:
            if path == "/":
                self.send_file(BASE / "page.html")
            elif path == "/api/state":
                with LOCK:
                    state = {k: v for k, v in JOB.items() if k not in ("proc", "log")}
                    state["log"] = list(JOB["log"])[-60:]
                self.send_json(state)
            elif path == "/api/check":
                presets = [{"id": k, "label": v.label, "notes": v.notes} for k, v in editor.STYLE_PRESETS.items()]
                self.send_json({"checks": health(), "config": engine.load_config(), "presets": presets})
            elif path == "/api/brain":
                engine.CLIPS_ROOT.mkdir(exist_ok=True)
                self.send_json(editor.BrainMemory(engine.CLIPS_ROOT).summary())
            elif path == "/api/clips":
                self.send_json(list_clips())
            elif path in ("/preview.jpg", "/frame.jpg"):
                self.send_file(BASE / path[1:])
            elif path.startswith("/media/"):
                target = (engine.CLIPS_ROOT / path[7:]).resolve()
                if engine.CLIPS_ROOT.resolve() not in target.parents or target.suffix != ".mp4":
                    return self.send_error(404)
                self.send_file(target, download="dl=1" in url.query)
            else:
                self.send_error(404)
        except (BrokenPipeError, ConnectionError):
            pass

    def do_POST(self):
        if not self.local_only():
            return
        if self.headers.get("X-Clipper") != "1":
            return self.send_error(403)
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        except ValueError:
            return self.send_json({"error": "Invalid JSON body"}, 400)

        if self.path == "/api/start":
            err = start_job(body)
            self.send_json({"error": err}, 400 if err else 200)
        elif self.path == "/api/stop":
            stop_job()
            self.send_json({"error": ""})
        elif self.path == "/api/open":
            engine.CLIPS_ROOT.mkdir(exist_ok=True)
            if os.name == "nt":
                os.startfile(engine.CLIPS_ROOT)
            self.send_json({"error": ""})
        elif self.path == "/api/feedback":
            res = handle_feedback(body)
            self.send_json(res, 400 if res.get("error") else 200)
        elif self.path == "/api/brain/vocab":
            brain = editor.BrainMemory(engine.CLIPS_ROOT)
            if body.get("remove"):
                summary = brain.remove_vocab(str(body["remove"]))
            else:
                summary = brain.add_vocab(str(body.get("word", "")), str(body.get("replacement", "")))
            self.send_json({"error": "", "brain": summary})
        elif self.path == "/api/brain/reset":
            summary = editor.BrainMemory(engine.CLIPS_ROOT).reset()
            self.send_json({"error": "", "brain": summary})
        elif self.path == "/api/style/analyze":
            ref_url = str(body.get("ref_url", "")).strip()
            if not re.match(r"https?://\S+$", ref_url):
                return self.send_json({"error": "Enter a valid YouTube URL starting with https://"}, 400)
            try:
                st = editor.analyze_reference_style(
                    ref_url, engine.CLIPS_ROOT, engine.YTDLP,
                    str(body.get("style_preset") or "pro_viral"),
                    str(body.get("gemini_key") or ""),
                )
                self.send_json({"error": "", "style": {"label": st.label, "notes": st.notes, "fps": st.fps,
                                                        "words_per_caption": st.words_per_caption,
                                                        "silence_cut_sec": st.silence_cut_sec}})
            except Exception as e:
                self.send_json({"error": f"Style analysis failed: {e}"}, 500)
        else:
            self.send_error(404)


def main() -> None:
    address = f"http://127.0.0.1:{PORT}"
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        print(f"OG SIDEX Clipper appears to be running already: {address}")
        webbrowser.open(address)
        return
    server.daemon_threads = True
    print(f"OG SIDEX Clipper is running at: {address}\nKeep this window open while using the app.")
    if not os.environ.get("CLIPPER_NO_BROWSER"):
        threading.Timer(0.8, webbrowser.open, [address]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop_job()


if __name__ == "__main__":
    main()
