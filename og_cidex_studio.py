"""OG SIDEX Clipper - Main Stream/VOD Pipeline (connected to editor.py)."""
import json
import math
import os
import re
import shutil
import statistics
import subprocess
import sys
import wave
from collections import Counter
from pathlib import Path

import numpy as np

import editor

# === CONFIGURATION ===
BASE_DIR = Path(__file__).resolve().parent
CLIPS_ROOT = BASE_DIR / "og_sidex_clips"
CONFIG_FILE = BASE_DIR / "config.json"
DEFAULT_PACK_DIR = Path(r"C:\Users\OGSIDEX\Documents\vids")
WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "small")
YTDLP = [sys.executable, "-m", "yt_dlp"]
GAP_SEC = 45.0

JOB_MODE = False


def emit(kind: str, **data) -> None:
    """Emit structured live progress events for the web UI."""
    if JOB_MODE:
        print("@@" + json.dumps({"kind": kind, **data}), flush=True)


def run_ffmpeg_progress(cmd: list[str], dur: float) -> None:
    if not JOB_MODE:
        return run_cmd(cmd)
    proc = subprocess.Popen(
        [cmd[0], "-progress", "pipe:1", "-nostats", *cmd[1:]],
        stdout=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
    )
    last = -1
    for line in proc.stdout:
        key, _, val = line.strip().partition("=")
        if key == "out_time_us" and val.isdigit():
            pct = min(99, int(int(val) / 1e6 / max(0.5, dur) * 100))
            if pct > last:
                last = pct
                emit("progress", pct=pct)
    if proc.wait():
        raise subprocess.CalledProcessError(proc.returncode, cmd)


def run_cmd(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True)


def ytdlp_text(args: list[str], timeout: int) -> str:
    res = subprocess.run(YTDLP + args, capture_output=True, encoding="utf-8", errors="replace", timeout=timeout)
    if res.returncode != 0:
        raise RuntimeError((res.stderr or "yt-dlp error").strip().splitlines()[-1])
    return res.stdout.strip()


def fmt_time(t: float) -> str:
    t = int(t)
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}"


def parse_time(s: str) -> float:
    """Parse '1240', '20:40' or '1:02:03' into seconds."""
    total = 0.0
    for part in s.strip().split(":"):
        total = total * 60 + float(part)
    return total


def get_video_id(url: str) -> str:
    m = re.search(r"(?:[?&]v=|youtu\.be/|/live/|/shorts/|twitch\.tv/videos/|kick\.com/.*videos?/)([A-Za-z0-9_-]{6,})", url)
    if m:
        return m.group(1)
    return re.sub(r"[^A-Za-z0-9_-]", "_", url).strip("_")[-40:]


def get_session_folders(vid_id: str) -> dict[str, Path]:
    base = CLIPS_ROOT / vid_id
    folders = {
        "base": base,
        "audio": base / "01_audio",
        "transcripts": base / "02_transcripts",
        "signals": base / "03_signals",
        "final": base / "04_final_clips",
    }
    for f in folders.values():
        f.mkdir(parents=True, exist_ok=True)
    return folders


# === 1. SIGNALS, AUDIO, TRANSCRIPT ===
def fetch_youtube_signals(url: str, signals_dir: Path) -> dict:
    heat_file = signals_dir / "heat.json"
    comments_file = signals_dir / "comments.json"
    print("[1/4] Fetching signals (heatmap, live chat, comments)...")

    if not heat_file.exists():
        try:
            raw = ytdlp_text(["--skip-download", "--print", "%(heatmap)j", "--", url], 180)
            if raw and raw not in ("NA", "null"):
                heat_file.write_text(raw, encoding="utf-8")
        except Exception as e:
            print(f"      Heatmap unavailable: {e}")

    if not list(signals_dir.glob("chat*.json")):
        try:
            ytdlp_text(
                ["--skip-download", "--write-subs", "--sub-langs", "live_chat",
                 "-o", str(signals_dir / "chat"), "--", url],
                3600,
            )
        except Exception as e:
            print(f"      Live chat unavailable: {e}")

    if not comments_file.exists():
        try:
            ytdlp_text(
                ["--skip-download", "--write-comments", "--extractor-args",
                 "youtube:comment_sort=top;max_comments=800,800,0,0",
                 "--print-to-file", "%(comments)j", str(comments_file),
                 "-o", str(signals_dir / "tmp"), "--", url],
                900,
            )
        except Exception as e:
            print(f"      Comments unavailable: {e}")

    chats = list(signals_dir.glob("chat*.json"))
    found = {
        "heat": heat_file if heat_file.exists() else None,
        "chat": chats[0] if chats else None,
        "comments": comments_file if comments_file.exists() else None,
    }
    print("      Found: " + (", ".join(k for k, v in found.items() if v) or "audio/motion only"))
    return found


def download_audio_only(url: str, audio_dir: Path) -> Path:
    def existing():
        return [p for p in audio_dir.glob("stream_audio.*") if p.suffix not in (".part", ".ytdl")]

    if existing():
        print(f"[2/4] Using cached audio: {existing()[0]}")
        return existing()[0]
    print("[2/4] Downloading audio track...")
    run_cmd(YTDLP + ["-f", "ba[ext=m4a]/ba/b", "-o", str(audio_dir / "stream_audio.%(ext)s"), "--", url])
    if not existing():
        raise RuntimeError("Audio download failed.")
    return existing()[0]


def convert_to_16k_wav(src_audio: Path, audio_dir: Path) -> Path:
    wav_out = audio_dir / "audio_16k.wav"
    if wav_out.exists():
        return wav_out
    tmp = audio_dir / "audio_16k.tmp.wav"
    run_cmd(["ffmpeg", "-v", "error", "-y", "-i", str(src_audio), "-vn", "-ac", "1", "-ar", "16000",
             "-c:a", "pcm_s16le", str(tmp)])
    tmp.replace(wav_out)
    return wav_out


def loudness_per_second(wav_path: Path) -> np.ndarray:
    out = []
    with wave.open(str(wav_path), "rb") as w:
        sr = w.getframerate()
        while True:
            chunk = w.readframes(sr)
            if len(chunk) < sr:
                break
            x = np.frombuffer(chunk, np.int16).astype(np.float32) / 32768
            out.append(20 * math.log10(float(np.sqrt(np.mean(x ** 2))) + 1e-6))
    return np.array(out)


_MODEL = None


def _is_repetitive_hallucination(text: str) -> bool:
    toks = re.findall(r"[A-Za-z0-9]+", text.lower())
    if len(toks) >= 4 and len(set(toks)) <= 2:
        return True
    for i in range(len(toks) - 2):
        if toks[i] == toks[i + 1] == toks[i + 2]:
            return True
    return False


def transcribe_clip(
    wav_path: Path,
    start: float,
    end: float,
    lang: str,
    brain: editor.BrainMemory | None = None,
) -> list[dict]:
    """Transcribe a single clip with tuned Hinglish prompt, Silero VAD & hallucination guard."""
    global _MODEL
    if _MODEL is None:
        from faster_whisper import WhisperModel
        print(f"    Loading Whisper model ({WHISPER_MODEL})...")
        _MODEL = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")

    with wave.open(str(wav_path), "rb") as w:
        sr = w.getframerate()
        w.setpos(min(int(start * sr), w.getnframes()))
        audio = np.frombuffer(w.readframes(int((end - start) * sr)), np.int16).astype(np.float32) / 32768

    custom_vocab = brain.data.get("custom_vocab", {}) if brain else {}
    init_prompt = editor.build_hinglish_prompt(brain) if lang == "hi" else None

    segments, _ = _MODEL.transcribe(
        audio,
        language=lang,
        initial_prompt=init_prompt,
        beam_size=5,
        vad_filter=True,
        vad_parameters={"threshold": 0.35, "min_silence_duration_ms": 350, "speech_pad_ms": 250},
        word_timestamps=True,
        condition_on_previous_text=False,
        no_speech_threshold=0.55,
        log_prob_threshold=-1.0,
        compression_ratio_threshold=2.0,
    )

    words = []
    for seg in segments:
        if getattr(seg, "no_speech_prob", 0.0) > 0.72:
            continue
        cleaned_seg = editor.romanize_hinglish(seg.text, custom_vocab)
        if _is_repetitive_hallucination(cleaned_seg):
            continue
        for w in seg.words or []:
            clean = editor.romanize_hinglish(w.word.strip(), custom_vocab)
            if clean:
                words.append({"w": clean, "s": round(start + w.start, 3), "e": round(start + w.end, 3)})
    return words


# === 2. MOMENT FINDER ===
def motion_per_second(url: str, signals_dir: Path, face_box: list[int] | None) -> tuple:
    cache = signals_dir / "motion.json"
    key = ",".join(map(str, face_box)) if face_box else ""
    if cache.exists():
        j = json.loads(cache.read_text(encoding="utf-8"))
        if j["face_box"] == key:
            return np.array(j["screen"]), np.array(j["face"])

    def existing():
        return [p for p in signals_dir.glob("lowres.*") if p.suffix not in (".part", ".ytdl", ".json")]

    if not existing():
        run_cmd(YTDLP + ["-N", "4", "-f", "wv*[height>=144]/bv*[height<=360]/w",
                         "-o", str(signals_dir / "lowres.%(ext)s"), "--", url])

    w, h, size = 96, 54, 96 * 54
    proc = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-i", str(existing()[0]), "-an", "-vf",
         f"fps=2,scale={w}:{h},format=gray", "-f", "rawvideo", "-"],
        stdout=subprocess.PIPE,
    )
    screen, face, prev = [], [], None
    if face_box:
        fx, fy, fw, fh = (v / 20 for v in face_box)
        x0, y0 = min(int(fx), w - 2), min(int(fy), h - 2)
        x1, y1 = min(w, max(x0 + 2, int(fx + fw))), min(h, max(y0 + 2, int(fy + fh)))
    while True:
        raw = proc.stdout.read(size)
        if len(raw) < size:
            break
        frame = np.frombuffer(raw, np.uint8).reshape(h, w).astype(np.float32)
        if prev is not None:
            diff = np.abs(frame - prev)
            screen.append(float(diff.mean()))
            if face_box:
                face.append(float(diff[y0:y1, x0:x1].mean()))
        prev = frame
    if proc.wait() or not screen:
        raise RuntimeError("Could not read low-res video stream.")

    def per_sec(v):
        return [round(max(v[i:i + 2]), 2) for i in range(0, len(v), 2)]

    data = {"face_box": key, "screen": per_sec(screen), "face": per_sec(face)}
    cache.write_text(json.dumps(data), encoding="utf-8")
    for p in existing():
        p.unlink(missing_ok=True)
    return np.array(data["screen"]), np.array(data["face"])


def local_median(x: np.ndarray, radius: int = 60) -> np.ndarray:
    if not len(x):
        return x
    pad = np.pad(x, radius, mode="reflect")
    view = np.lib.stride_tricks.sliding_window_view(pad, 2 * radius + 1)
    return np.concatenate([np.median(view[i:i + 4000], axis=1) for i in range(0, len(x), 4000)])


def build_moment_queue(rms: np.ndarray, signals: dict, queue_file: Path, screen=None, face=None) -> list[dict]:
    dur, bin_sec = len(rms), 5
    nb = int(dur // bin_sec) + 2
    layers: dict[str, list[float]] = {}

    def add(t: float, val: float, tag: str, cap: float = 4.0, stack: bool = False) -> None:
        b = int(t // bin_sec)
        if 0 <= b < nb and val > 0:
            layer = layers.setdefault(tag, [0.0] * nb)
            layer[b] = min(cap, layer[b] + val if stack else max(layer[b], val))

    base = local_median(rms)
    for i in range(dur):
        # Continuous loudness spike without premature 10.0 saturation
        add(i, (rms[i] - base[i] - 3.5) / 3.5, "loud", 4.5)

    for tag, series in (("action", screen), ("reaction", face)):
        if series is None or not len(series):
            continue
        normal = local_median(series)
        for i in range(min(dur, len(series))):
            add(i, (series[i] / (normal[i] + 1.0) - 1.5), tag, 3.0)

    if signals.get("heat"):
        try:
            hm = [h for h in json.loads(signals["heat"].read_text(encoding="utf-8")) if h["start_time"] >= 30]
            vals = [h["value"] for h in hm]
            med, top = statistics.median(vals), max(vals)
            for h in hm:
                for t in range(int(h["start_time"]), int(h["end_time"]), bin_sec):
                    add(t, 5.5 * (h["value"] - med) / (top - med + 1e-9), "retention", 5.5)
        except Exception as e:
            print(f"      Could not parse heatmap: {e}")

    if signals.get("chat"):
        hy_re = re.compile(
            r"\b(LMA+O+|LO+L+|NO+ ?WA+Y+|CLIP|WTF|OMG|BRO+|CRAZY|AYO+|GOAT|OP|BAWAL|KHATARNAK)\b|😂|🤣|💀|🔥",
            re.I,
        )
        cnt, hy = Counter(), Counter()
        with signals["chat"].open(encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                try:
                    r = json.loads(line).get("replayChatItemAction", {})
                    off = r.get("videoOffsetTimeMsec")
                    for a in r.get("actions", []):
                        it = a.get("addChatItemAction", {}).get("item", {})
                        m = it.get("liveChatTextMessageRenderer") or it.get("liveChatPaidMessageRenderer")
                        if not m or off is None:
                            continue
                        txt = "".join(
                            x.get("text") or x.get("emoji", {}).get("emojiId", "")
                            for x in m.get("message", {}).get("runs", [])
                        )
                        b = int(int(off) / 1000 // bin_sec)
                        cnt[b] += 1
                        hy[b] += bool(hy_re.search(txt))
                except Exception:
                    continue
        for b in range(nb):
            med_c = max(statistics.median([cnt.get(k, 0) for k in range(max(0, b - 36), b)] or [1]), 1)
            if cnt.get(b, 0) >= 3:
                add(b * bin_sec - 10, 1.8 * max(0.0, cnt[b] / med_c - 1.3) + 1.5 * hy.get(b, 0) / cnt[b], "chat", 5.0)

    if signals.get("comments"):
        ts_re = re.compile(r"\b(?:(\d{1,2}):)?(\d{1,2}):(\d{2})\b")
        try:
            first = signals["comments"].read_text(encoding="utf-8").splitlines()[0]
            for c in json.loads(first) or []:
                hits = list(ts_re.finditer(c.get("text", "")))
                if not hits or len(hits) > 2:
                    continue
                for m in hits:
                    t = int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
                    add(t, 1.0 + math.log10((c.get("like_count") or 0) + 1) / 2.0, "comments", 4.5, stack=True)
        except Exception as e:
            print(f"      Could not parse comments: {e}")

    done = []
    if queue_file.exists():
        done = [q for q in json.loads(queue_file.read_text(encoding="utf-8")) if q["status"] != "new"]

    scores = []
    for i in range(nb):
        active_tags = sum(1 for layer in layers.values() if layer[i] > 0.35)
        synergy = 1.4 * max(0, active_tags - 1)
        scores.append(sum(layer[i] for layer in layers.values()) + synergy)

    smoothed = [scores[i] + 0.35 * sum(scores[max(0, i - 1):i] + scores[i + 1:i + 2]) for i in range(nb)]
    queue, taken = [], [q.get("peak", q["t"]) for q in done]
    for i in sorted(range(nb), key=lambda k: -smoothed[k]):
        if smoothed[i] <= 0.5 or len(queue) >= 150:
            break
        lo, hi = max(0, i * bin_sec - 5), min(dur, i * bin_sec + 10)
        if hi <= lo:
            continue
        peak = float(lo + int(np.argmax(rms[lo:hi])))
        if any(abs(peak - x) < GAP_SEC for x in taken):
            continue
        taken.append(peak)
        why = [tag for tag, layer in layers.items() if any(layer[max(0, i - 1):i + 2])]
        queue.append({"t": float(i * bin_sec), "peak": peak, "score": round(smoothed[i], 2),
                      "why": sorted(why), "status": "new"})

    queue += done
    save_queue(queue, queue_file)
    return queue


def save_queue(queue: list[dict], queue_file: Path) -> None:
    queue_file.write_text(json.dumps(queue, ensure_ascii=False, indent=2), encoding="utf-8")


def clip_window(peak: float, clip_dur: float, words: list[dict], total: float, lead: float) -> float:
    start = max(0.0, min(peak - lead, total - clip_dur))
    for w in words:
        if w["s"] < start < w["e"]:
            return max(0.0, w["s"] - 0.1)
    return start


# === 3. TARGETED SECTION DOWNLOAD ===
def download_video_section(url: str, start_sec: float, end_sec: float, out_mp4: Path) -> Path:
    out_mp4.unlink(missing_ok=True)
    print(f"    Downloading clip segment {fmt_time(start_sec)} - {fmt_time(end_sec)}...")
    run_cmd(YTDLP + [
        "-N", "4",
        "-f", "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/bv*[height<=1080]+ba/b[height<=1080]/b",
        "--merge-output-format", "mp4",
        "--download-sections", f"*{start_sec:.2f}-{end_sec:.2f}",
        "--force-keyframes-at-cuts",
        "-o", str(out_mp4), "--", url,
    ])
    return out_mp4


# === PIPELINE ===
class ClipError(Exception):
    pass


def check_ffmpeg() -> None:
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise ClipError("ffmpeg was not found. Run setup.bat, then restart your terminal/window.")


def load_config() -> dict:
    try:
        return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def parse_face(text: str) -> list[int] | None:
    if not text or text.lower() == "no":
        return None
    try:
        parts = [int(float(x)) for x in text.split(",")]
    except ValueError:
        parts = []
    if len(parts) != 4 or parts[2] <= 0 or parts[3] <= 0:
        raise ClipError("Invalid facecam box. Expected format: x,y,w,h")
    return parts


def download_with_retry(url: str, start: float, end: float, out: Path) -> None:
    try:
        download_video_section(url, start, end, out)
    except subprocess.CalledProcessError:
        print("    Download failed, retrying once...")
        download_video_section(url, start, end, out)


def grab_frame(url: str, at: str) -> Path:
    """Grab one stream frame for selecting the facecam box."""
    check_ffmpeg()
    t = parse_time(at or "1:00")
    temp, frame = BASE_DIR / "_frame_temp.mp4", BASE_DIR / "frame.jpg"
    frame.unlink(missing_ok=True)
    emit("stage", name="download", text="Downloading preview frame")
    download_with_retry(url, t, t + 2, temp)
    run_cmd(["ffmpeg", "-v", "error", "-y", "-i", str(temp), "-frames:v", "1", "-vf", "scale=-2:1080",
             "-update", "1", str(frame)])
    temp.unlink(missing_ok=True)
    emit("frame")
    return frame


def run(o: dict) -> int:
    """Run full clip extraction & pro editing pipeline."""
    check_ffmpeg()
    url = o["url"].strip()
    action = str(o.get("action", "1"))
    batch = int(o.get("batch", 3))
    clip_dur = float(o.get("clip_dur", 35))
    lang = (o.get("lang") or "hi").lower()
    captions = bool(o.get("captions", True))
    face_box = parse_face(o.get("face", ""))
    pack_dir = Path(o.get("pack") or DEFAULT_PACK_DIR)
    preset_name = o.get("style_preset") or "pro_viral"
    ref_url = (o.get("ref_url") or "").strip()
    gemini_key = (o.get("gemini_key") or os.environ.get("GEMINI_API_KEY", "")).strip()
    layout_override = o.get("layout_mode", "auto")
    face_layout_override = o.get("face_layout", "auto")
    smart_cuts_opt = o.get("smart_cuts", True)
    auto_learn = bool(o.get("auto_learn", True))

    times = []
    if action == "3":
        try:
            times = [parse_time(x) for x in str(o.get("times", "")).split(",") if x.strip()]
        except ValueError:
            pass
        if not times:
            raise ClipError("Invalid timestamps. Use comma-separated format like: 12:30, 1:02:03")

    CLIPS_ROOT.mkdir(exist_ok=True)
    brain = editor.BrainMemory(CLIPS_ROOT)
    folders = get_session_folders(get_video_id(url))
    queue_file = folders["signals"] / "clip_queue.json"
    print(f"\n   Session folder: {folders['base']}")

    assets = editor.scan_editing_pack(pack_dir, CLIPS_ROOT)
    print(
        f"   Pack -> Music: {len(assets['music'])}, "
        f"Impact SFX: {len(assets['sfx_impact'])}, Whoosh SFX: {len(assets['sfx_whoosh'])}, "
        f"Memes: {len(assets['memes'])}"
    )

    CONFIG_FILE.write_text(
        json.dumps({
            "lang": lang,
            "pack": str(pack_dir),
            "face": ",".join(map(str, face_box)) if face_box else "",
            "style_preset": preset_name,
            "ref_url": ref_url,
            "gemini_key": gemini_key,
            "layout_mode": layout_override,
            "face_layout": face_layout_override,
            "smart_cuts": bool(smart_cuts_opt),
            "auto_learn": auto_learn,
        }),
        encoding="utf-8",
    )

    emit("stage", name="info", text="Checking stream status")
    live = ""
    try:
        live = ytdlp_text(["--skip-download", "--print", "%(live_status)s", "--", url], 180)
    except Exception as e:
        print(f"   (Stream status check skipped: {e})")
    if live == "is_live":
        raise ClipError("This stream is currently LIVE. Run after it ends and becomes a VOD.")

    # Resolve editing style (optional Reference YouTube URL + Self-Learning Brain)
    emit("stage", name="style", text="Loading AI editing style")
    if ref_url:
        try:
            emit("note", text="Analyzing reference YouTube video style...")
            base_style = editor.analyze_reference_style(ref_url, CLIPS_ROOT, YTDLP, preset_name, gemini_key)
            print(f"   Reference style loaded: {base_style.notes}")
        except Exception as e:
            emit("note", text=f"Reference style analysis failed ({e}); using {preset_name} preset.")
            base_style = editor.get_preset(preset_name)
    else:
        base_style = editor.get_preset(preset_name)

    style = brain.apply_to_style(base_style) if auto_learn else base_style
    if layout_override in ("blur_cinema", "full_zoom"):
        style.layout_no_face = layout_override
    if face_layout_override in ("game_top", "face_top"):
        style.face_layout = face_layout_override
    style.smart_jump_cuts = bool(smart_cuts_opt)

    need_queue = action == "1" or (action == "2" and not queue_file.exists())
    signals = {}
    if need_queue:
        emit("stage", name="signals", text="Collecting heatmap, chat & comments")
        signals = fetch_youtube_signals(url, folders["signals"])
    emit("stage", name="audio", text="Downloading audio")
    audio = download_audio_only(url, folders["audio"])
    wav = convert_to_16k_wav(audio, folders["audio"])
    rms = loudness_per_second(wav)
    total = float(len(rms))

    queue = None
    if action == "3":
        times = [t for t in times if 0 <= t < total]
        if not times:
            raise ClipError(f"Timestamps are outside stream duration ({fmt_time(total)}).")
        selected = [{"t": t, "peak": t, "why": ["manual"], "status": "new", "lead": 3.0} for t in times]
    else:
        if need_queue:
            screen = face = None
            emit("stage", name="motion", text="Scanning gameplay & facecam motion")
            try:
                screen, face = motion_per_second(url, folders["signals"], face_box)
            except Exception as e:
                emit("note", text="Low-res motion scan skipped; ranking with audio & YouTube signals.")
                print(f"   Motion scan skipped: {e}")
            emit("stage", name="moments", text="Finding top viral moments")
            queue = build_moment_queue(rms, signals, queue_file, screen, face)
        else:
            queue = json.loads(queue_file.read_text(encoding="utf-8"))
        selected = [x for x in queue if x["status"] == "new"][:batch]
    if not selected:
        raise ClipError("No new moments left in queue. Switch to 'Custom timestamps' mode.")

    print(f"\n[4/4] Creating {len(selected)} pro Short(s) using '{style.label}'...")
    nums = [int(m.group(1)) for p in folders["final"].glob("OG_SIDEX_Clip_*.mp4")
            if (m := re.match(r"OG_SIDEX_Clip_(\d+)", p.name))]
    clip_num, made, last_error = max(nums, default=0), 0, ""

    for i, item in enumerate(selected, 1):
        clip_num += 1
        peak = item.get("peak", item["t"])
        start = clip_window(peak, clip_dur, [], total, item.get("lead", min(8.0, clip_dur * 0.3)))
        temp = folders["final"] / f"_temp_{clip_num:02d}.mp4"
        final = folders["final"] / f"OG_SIDEX_Clip_{clip_num:02d}_{int(start)}s.mp4"
        print(f"\n--- Clip #{clip_num} | {fmt_time(peak)} | signals: {','.join(item['why'])}")
        try:
            # Re-apply latest brain tuning before each clip so self-improvement adapts clip-by-clip!
            if auto_learn:
                style = brain.apply_to_style(base_style)
                if layout_override in ("blur_cinema", "full_zoom"):
                    style.layout_no_face = layout_override
                if face_layout_override in ("game_top", "face_top"):
                    style.face_layout = face_layout_override
                style.smart_jump_cuts = bool(smart_cuts_opt)

            emit("stage", name="download", text=f"Clip {i}/{len(selected)}: downloading video segment")
            download_with_retry(url, start, start + clip_dur, temp)

            words = []
            if captions:
                emit("stage", name="captions", text=f"Clip {i}/{len(selected)}: transcribing Hinglish captions")
                try:
                    words = transcribe_clip(wav, start, min(total, start + clip_dur), lang, brain)
                except Exception as e:
                    captions = False
                    emit("note", text=f"Captions failed, continuing without captions: {e}")
                    print(f"    Captions failed: {e}")

            item["hook"] = editor.make_smart_hook(
                words, peak, custom_hook=o.get("hook", ""), why=item["why"], style=style, gemini_key=gemini_key,
            )
            emit("stage", name="edit", text=f"Clip {i}/{len(selected)}: pro 60fps editing")
            render_info = editor.render_pro_vertical_clip(
                temp, start, clip_dur, peak - start, words, item["hook"], final, assets,
                face_box=face_box, style=style, brain=brain if auto_learn else None,
                pack_dir=pack_dir, progress_cb=run_ffmpeg_progress,
                preview_path=os.environ.get("CLIPPER_PREVIEW"),
            )

            final.with_suffix(".json").write_text(
                json.dumps({
                    "hook": item["hook"],
                    "time": fmt_time(peak),
                    "why": item["why"],
                    "url": url,
                    "style_label": style.label,
                    "ref_url": ref_url,
                    "layout": render_info["layout"],
                    "fps": render_info["fps"],
                    "paced_duration": render_info["paced_duration"],
                    "jump_cuts": render_info["jump_cuts"],
                    "used_assets": render_info["used_assets"],
                    "quality_score": render_info["audit"]["score"],
                    "audit": render_info["audit"],
                    "feedback": None,
                }, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            item.update(status="done", file=str(final))
            made += 1
            emit("clip", file=final.relative_to(CLIPS_ROOT).as_posix())
            print(f"    READY ({render_info['audit']['score']}/100): {final}")
        except Exception as err:
            clip_num -= 1
            last_error = str(err)
            item["fails"] = item.get("fails", 0) + 1
            if item["fails"] >= 3:
                item["status"] = "skipped"
            print(f"    Error: {err}")
        finally:
            temp.unlink(missing_ok=True)
            if queue is not None:
                save_queue(queue, queue_file)

    print(f"\n{made}/{len(selected)} clip(s) saved to: {folders['final']}")
    if queue is not None:
        print(f"{sum(x['status'] == 'new' for x in queue)} moments remaining in queue.")
    if not made:
        raise ClipError(f"No clips could be created. Last error: {last_error}")
    emit("done", made=made, total=len(selected))
    return made


# === CONSOLE ===
def ask(prompt: str, default: str = "") -> str:
    return input(prompt).strip().strip('"') or default


def ask_number(prompt: str, default: float, lo: float, hi: float) -> float:
    while True:
        try:
            v = float(ask(prompt, str(default)))
            if lo <= v <= hi:
                return v
        except ValueError:
            pass
        print(f"   Enter a number between {lo:g} and {hi:g}.")


def interactive() -> None:
    cfg = load_config()
    print("\n   OG SIDEX CLIPPER (Console Mode)\n")
    o = {"url": ""}
    while not o["url"]:
        o["url"] = ask("1. Stream / VOD URL: ")
    o["action"] = ask("2. Mode: 1 = Fresh Scan, 2 = More Moments, 3 = Custom Timestamps [1]: ", "1")
    o["batch"] = int(ask_number("3. How many clips? [3]: ", 3, 1, 50)) if o["action"] != "3" else 1
    o["clip_dur"] = ask_number("   Clip duration in seconds [35]: ", 35, 10, 180)
    o["lang"] = ask(f"   Caption language (hi = Hinglish, en = English) [{cfg.get('lang', 'hi')}]: ", cfg.get("lang", "hi"))
    o["ref_url"] = ask("   Optional Reference YouTube URL for style inspiration [none]: ", cfg.get("ref_url", ""))
    if o["action"] == "3":
        o["times"] = ask("   Timestamps (e.g. 20:40, 1:02:03): ")
    o["face"] = ask(f"   Facecam box x,y,w,h ('no' = auto cinema) [{cfg.get('face') or 'auto'}]: ", cfg.get("face", ""))
    o["pack"] = ask(f"   Editing pack folder [{cfg.get('pack', DEFAULT_PACK_DIR)}]: ", str(cfg.get("pack", DEFAULT_PACK_DIR)))
    o["captions"] = ask("   Enable captions? (y/n) [y]: ", "y").lower() != "n"
    run(o)


def main() -> None:
    global JOB_MODE
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace", line_buffering=True)
    try:
        if len(sys.argv) == 3 and sys.argv[1] == "--job":
            JOB_MODE = True
            o = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
            if o.get("mode") == "frame":
                grab_frame(o["url"], o.get("at", ""))
                emit("done", made=0, total=0)
            else:
                run(o)
        else:
            interactive()
    except KeyboardInterrupt:
        print("\nStopped by user.")
    except ClipError as e:
        emit("error", text=str(e))
        print(f"\n{e}")
        sys.exit(1)
    except Exception as e:
        import traceback
        traceback.print_exc()
        emit("error", text=f"{type(e).__name__}: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
