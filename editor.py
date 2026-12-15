"""OG SIDEX Clipper - Dedicated Editing, Style Inspiration & Self-Learning Module.

All visual, audio, pacing, caption, hook, reference-style, and self-improvement
logic lives here. Edit this file to customize editing without touching the
stream-scanning or downloading pipeline in og_cidex_studio.py.
"""
from __future__ import annotations

import base64
import json
import math
import os
import random
import re
import shutil
import statistics
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1920

# === STYLE PRESETS & PROFILE ===
@dataclass
class StyleProfile:
    name: str = "pro_viral"
    label: str = "Pro Viral Short (xWe5pEGJ9Sw Style)"
    fps: int = 60
    # Layout when face_box is NOT set: "blur_cinema" (full HUD visible) or "full_zoom" (9:16 crop)
    layout_no_face: str = "blur_cinema"
    # Layout when face_box IS set: "game_top" (like xWe5pEGJ9Sw) or "face_top"
    face_layout: str = "game_top"
    split_ratio: float = 0.58          # top panel height fraction in split mode
    cinema_zoom: float = 1.06          # slight trim of outer stream borders in blur_cinema
    trim_window_bar: bool = True       # trims top/bottom 3% edges to hide stream title bars

    # Pacing & Dynamic Motion
    smart_jump_cuts: bool = True
    silence_cut_sec: float = 1.15      # cut dead air longer than this (seconds)
    keep_breath_sec: float = 0.20      # natural pause left around cuts
    zoom_strength: float = 0.16        # dynamic zoom-in / zoom-out amplitude
    zoom_pulse_every: float = 5.2      # zoom-in/out breathing cycle period (sec)

    # Captions (ASS animated)
    words_per_caption: int = 2         # 1-2 punchy words like xWe5pEGJ9Sw
    caption_font: str = "Luckiest Guy"
    caption_size: int = 100
    caption_y_split: float = 0.565     # right on/above split boundary
    caption_y_cinema: float = 0.725    # cleanly below gameplay box, above Shorts UI
    caption_y_full: float = 0.70
    caption_active_hex: str = "00E6FF" # ASS BGR for bright yellow (#FFE600)
    caption_base_hex: str = "FFFFFF"
    caption_pop: bool = True

    # Hook Card
    hook_duration: float = 3.0
    hook_max_words: int = 7
    hook_y_split: int = 260
    hook_y_cinema: int = 210
    hook_y_full: int = 250

    # Color & Polish
    contrast: float = 1.06
    saturation: float = 1.14
    brightness: float = 0.01
    sharpen: float = 0.45

    # Audio & Pack Assets
    bgm_volume: float = 0.11
    duck_amount: float = 5.0           # sidechain compression ratio under speech
    sfx_volume: float = 0.45
    use_sfx: bool = True
    use_memes: bool = False            # disabled by default for clean pro Shorts; enable in fast_meme
    meme_volume: float = 0.35

    # Provenance
    source_url: str = ""
    notes: str = "Modeled on high-retention 60fps YouTube Shorts (xWe5pEGJ9Sw)."


STYLE_PRESETS: dict[str, StyleProfile] = {
    "pro_viral": StyleProfile(),
    "fast_meme": StyleProfile(
        name="fast_meme",
        label="Fast-Paced Meme & Gaming",
        fps=60,
        layout_no_face="blur_cinema",
        silence_cut_sec=0.85,
        zoom_strength=0.20,
        zoom_pulse_every=4.2,
        words_per_caption=1,
        caption_font="Luckiest Guy",
        caption_size=108,
        contrast=1.08,
        saturation=1.18,
        sfx_volume=0.60,
        use_memes=True,
        notes="Snappy 1-word Luckiest Guy captions, tight jump cuts, strong zoom-in/out & emotion meme SFX.",
    ),
    "clean_split": StyleProfile(
        name="clean_split",
        label="Clean Split Commentary",
        fps=60,
        layout_no_face="blur_cinema",
        face_layout="game_top",
        split_ratio=0.56,
        silence_cut_sec=1.40,
        zoom_strength=0.11,
        zoom_pulse_every=6.5,
        words_per_caption=2,
        caption_font="Burbank Big Condensed",
        caption_size=98,
        contrast=1.04,
        saturation=1.10,
        bgm_volume=0.09,
        use_memes=False,
        notes="Balanced commentary pacing with subtle zooms and clean typography.",
    ),
    "full_bleed": StyleProfile(
        name="full_bleed",
        label="Full-Screen Vertical Zoom",
        fps=60,
        layout_no_face="full_zoom",
        silence_cut_sec=1.05,
        zoom_strength=0.18,
        zoom_pulse_every=4.8,
        words_per_caption=2,
        caption_font="Luckiest Guy",
        caption_size=102,
        use_memes=False,
        notes="Full 9:16 edge-to-edge frame with smooth continuous zoom-in & zoom-out waves.",
    ),
}


def get_preset(name: str) -> StyleProfile:
    base = STYLE_PRESETS.get(name, STYLE_PRESETS["pro_viral"])
    return StyleProfile(**asdict(base))


# === HINGLISH DICTIONARY & CLEANER ===
_CONS = {
    **dict(zip(
        "कखगघङचछजझञटठडढणतथदधनपफबभमयरलळवशषसह",
        "k kh g gh n ch chh j jh n t th d dh n t th d dh n p ph b bh m y r l l v sh sh s h".split(),
    )),
    # Precomposed Unicode Nukta consonants (U+0958..U+095F) so ड़/ज़/फ़ never drop!
    "क़": "q", "ख़": "kh", "ग़": "gh", "ज़": "z", "ड़": "r", "ढ़": "rh", "फ़": "f", "य़": "y",
}
_VOWELS = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "i", "उ": "u", "ऊ": "oo",
    "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o", "ऍ": "e",
}
_MATRAS = {
    "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "ृ": "ri",
    "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o", "ॅ": "e",
}
_NUKTA = {"k": "q", "ph": "f", "j": "z", "d": "r", "dh": "rh"}

# High-frequency Hindi & English-in-Devanagari corrections so captions read like real Hinglish
_HINGLISH_COMMON = {
    "में": "mein", "मैं": "main", "नहीं": "nahi", "हैं": "hain", "है": "hai",
    "यह": "yeh", "वह": "woh", "हूँ": "hoon", "हूं": "hoon", "हाँ": "haan", "हां": "haan",
    "क्या": "kya", "कैसे": "kaise", "क्यों": "kyun", "कब": "kab", "कहाँ": "kahan", "कहां": "kahan",
    "यहाँ": "yahan", "यहां": "yahan", "वहाँ": "wahan", "वहां": "wahan",
    "भाई": "bhai", "यार": "yaar", "अरे": "arre", "ओए": "oye", "चलो": "chalo",
    "देख": "dekh", "देखो": "dekh", "देखते": "dekhte", "अब": "ab", "अभी": "abhi",
    "कोई": "koi", "कुछ": "kuch", "बहुत": "bohot", "अच्छा": "achha", "ठीक": "theek",
    "मज़ा": "maza", "मजा": "maza", "हुआ": "hua", "गया": "gaya", "गयी": "gayi", "गई": "gayi",
    "चुका": "chuka", "चुके": "chuke", "चुकी": "chuki", "रहा": "raha", "रहे": "rahe", "रही": "rahi",
    "था": "tha", "थे": "the", "थी": "thi", "हो": "ho", "कर": "kar", "करो": "karo", "करना": "karna",
    "मुझे": "mujhe", "तुम्हें": "tumhe", "मेरा": "mera", "तेरा": "tera", "अपना": "apna",
    "हमारा": "humara", "इसका": "iska", "उसका": "uska", "उनका": "unka",
    "और": "aur", "पर": "par", "लेकिन": "lekin", "अगर": "agar", "मतलब": "matlab",
    "समझ": "samajh", "लगता": "lagta", "लगाता": "lagata", "हाथ": "haath", "बात": "baat", "ताइस": "ta is",
    "छोड़": "chhod", "चोड़": "chhod", "छोड़ो": "chhodo", "छी": "chhi", "ची": "chhi", "बेखार": "bekar",
    "जल्गी": "jaldi", "चाहिए": "chahiye", "चाहो": "chahiye", "अरे": "arre", "ओ": "o", "वो": "woh",
    "अबै": "abe", "अबे": "abe", "बे": "abe", "कहां": "kahan", "लेलो": "le lo", "देदो": "de do",
    "ले": "le", "लो": "lo", "दे": "de", "दो": "do", "आ": "aa", "जा": "ja",
    "बंदा": "banda", "बंदे": "bande", "मर": "mar", "मार": "maar", "मारा": "maara",
    "बच": "bach", "बचा": "bacha", "भाग": "bhaag", "रुक": "ruk", "रुको": "ruko",
    "सुन": "sun", "सुनो": "suno", "बोल": "bol", "बता": "bata", "पता": "pata",
    "जल्दी": "jaldi", "सही": "sahi", "गलत": "galat", "बेकार": "bekar", "खतरनाक": "khatarnak",
    "ज़हर": "zeher", "जहर": "zeher", "गज़ब": "gazab", "गजब": "gazab",
    # Common English gaming words transcribed into Devanagari by Whisper
    "विलेज": "village", "भिलेज": "village", "विलेजर": "villager", "स्मैल्ट": "smelt", "स्मेल्ट": "smelt",
    "डायमंड": "diamond", "आयरन": "iron", "गोल्ड": "gold", "नेदराइट": "netherite",
    "क्लच": "clutch", "गाइज़": "guys", "गाइस": "guys", "ब्रो": "bro", "वेट": "wait",
    "चेक": "check", "फर्नांस": "furnace", "क्राफ्ट": "craft", "क्राफ्टिंग": "crafting",
    "सर्वर": "server", "गेम": "game", "प्लेयर": "player", "डैमेज": "damage",
    "हेल्थ": "health", "किल": "kill", "रश": "rush", "कैंप": "camp", "स्पॉन": "spawn",
    "लूट": "loot", "शॉट": "shot", "हेडशॉट": "headshot", "रिवाइव": "revive",
    "पोर्शन": "potion", "एंचांट": "enchant", "टोटेम": "totem", "क्रीपर": "creeper",
    "ज़ॉम्बी": "zombie", "स्केलेटन": "skeleton", "ड्रैगन": "dragon", "एंड": "end",
    "बॉट": "bot", "प्रो": "pro", "नूब": "noob", "हैकर": "hacker", "ओपी": "OP",
    "सीन": "scene", "लेवल": "level", "टीम": "team", "मैच": "match", "विन": "win",
    "लॉस": "loss", "चैलेंज": "challenge", "सरप्राइज": "surprise", "वीडियो": "video",
    "शॉर्ट्स": "shorts", "चैनल": "channel", "सब्सक्राइब": "subscribe", "लाइक": "like",
    "कमेंट": "comment", "चैट": "chat", "लाइव": "live", "स्ट्रीम": "stream",
}

_FILLER_TOKENS = {"uh", "um", "umm", "uhh", "hmm", "hmmm", "ah", "ahh", "eh"}


def _roman_word(word: str) -> str:
    syl = []
    for ch in word:
        if ch in _CONS:
            syl.append([_CONS[ch], "a", True, ""])
        elif ch in _VOWELS:
            syl.append(["", _VOWELS[ch], False, ""])
        elif ch in _MATRAS and syl:
            syl[-1][1:3] = [_MATRAS[ch], False]
        elif ch == "्" and syl:
            syl[-1][1:3] = ["", False]
        elif ch == "़" and syl:
            syl[-1][0] = _NUKTA.get(syl[-1][0], syl[-1][0])
        elif ch in "ंँ" and syl:
            syl[-1][3] += "n"
        elif ch == "ः" and syl:
            syl[-1][3] += "h"
    if len(syl) > 1 and syl[-1][2] and not syl[-1][3]:
        syl[-1][1] = ""
    for i in range(len(syl) - 2, 0, -1):
        c, v, inherent, tail = syl[i]
        if inherent and v and not tail and syl[i - 1][1] and syl[i + 1][0] and syl[i + 1][1]:
            syl[i][1] = ""
    return "".join(c + v + t for c, v, _, t in syl)


def romanize_hinglish(text: str, custom_vocab: dict[str, str] | None = None) -> str:
    """Convert Devanagari + mixed text into clean Roman Hinglish (ASCII-safe)."""
    vocab = dict(_HINGLISH_COMMON)
    if custom_vocab:
        vocab.update(custom_vocab)

    def repl(m):
        w = m.group(0)
        return vocab.get(w) or _roman_word(w)

    text = text.replace("।", ".").replace("॥", ".")
    text = text.translate(str.maketrans("०१२३४५६७८९", "0123456789"))
    out = re.sub(r"[\u0900-\u097F]+", repl, text)
    # Strip any leaked non-Latin scripts (Japanese/CJK/Arabic/etc. Whisper hallucinations)
    out = re.sub(r"[^\x20-\x7E’]", "", out)
    # Fix common Hinglish phonetic artifacts from Whisper
    out = re.sub(r"\bhuaa\b", "hua", out, flags=re.I)
    out = re.sub(r"\bbhilej\b|\bvilej\b|\bvlej\b", "village", out, flags=re.I)
    out = re.sub(r"\blaga\s+tais\b", "lagata is", out, flags=re.I)
    out = re.sub(r"\blaga\s+ta\b", "lagata", out, flags=re.I)
    out = re.sub(r"\b(?:badni|baadni|baad\s+ni|baatni)\b", "baat nahi", out, flags=re.I)
    out = re.sub(r"\b(?:bhe|bhae)\b", "bhai", out, flags=re.I)
    out = re.sub(r"\b(?:chhor|chor|chhoro|chodo)\b", "chhod", out, flags=re.I)
    out = re.sub(r"\b(?:bekhar|vekar|bekaar)\b", "bekar", out, flags=re.I)
    out = re.sub(r"\b(?:jalli|jalgi|jali)\b", "jaldi", out, flags=re.I)
    out = re.sub(r"\b(?:chege|chevi)\b", "chahiye", out, flags=re.I)
    out = re.sub(r"\btim\s+(?:chhij|chiz|cheez)\b", "Tim Cheese", out, flags=re.I)
    out = re.sub(r"\b(?:aur\s+rer|arey)\b", "arre", out, flags=re.I)
    if custom_vocab:
        for wrong, right in custom_vocab.items():
            if wrong.isascii() and right:
                out = re.sub(rf"\b{re.escape(wrong)}\b", right, out, flags=re.I)
    return re.sub(r"\s+", " ", out).strip()


# === SELF-LEARNING BRAIN MEMORY ===
class BrainMemory:
    """Persistent self-improving memory across videos & clips.

    Learns from:
    1) Automated post-render quality audits (fixes dead air, loudness, caption issues)
    2) User clip feedback (Like / Dislike + specific issue tags)
    3) Custom Hinglish vocabulary & channel/game names
    4) Asset quality tracking (promotes good SFX/music, blacklists bad ones)
    """

    def __init__(self, clips_root: Path):
        self.dir = clips_root / "_brain"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "brain.json"
        self.data = self._load()

    def _default(self) -> dict:
        return {
            "version": 1,
            "renders_count": 0,
            "avg_quality": 0.0,
            "history": [],                 # last 40 render audits
            "adjustments": {               # learned deltas applied to any StyleProfile
                "silence_cut_delta": 0.0,
                "zoom_strength_delta": 0.0,
                "bgm_volume_delta": 0.0,
                "sfx_volume_delta": 0.0,
                "words_per_caption_override": None,
                "prefer_blur_cinema": None,
                "use_memes_override": None,
            },
            "feedback_counts": {},
            "custom_vocab": {              # Hinglish / channel terms fed to Whisper & cleaner
                "OGSIDEX": "OGSIDEX",
                "clutch": "clutch",
                "village": "village",
                "smelt": "smelt",
            },
            "asset_scores": {},            # rel_path -> int score; <= -2 is blacklisted
        }

    def _load(self) -> dict:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                base = self._default()
                base.update({k: v for k, v in raw.items() if k in base})
                if isinstance(raw.get("adjustments"), dict):
                    base["adjustments"].update(raw["adjustments"])
                return base
            except (OSError, ValueError):
                pass
        return self._default()

    def save(self) -> None:
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")

    def apply_to_style(self, style: StyleProfile) -> StyleProfile:
        adj = self.data["adjustments"]
        s = StyleProfile(**asdict(style))
        s.silence_cut_sec = max(0.55, min(2.2, round(s.silence_cut_sec + float(adj.get("silence_cut_delta", 0)), 2)))
        s.zoom_strength = max(0.03, min(0.22, round(s.zoom_strength + float(adj.get("zoom_strength_delta", 0)), 3)))
        s.bgm_volume = max(0.03, min(0.24, round(s.bgm_volume + float(adj.get("bgm_volume_delta", 0)), 3)))
        s.sfx_volume = max(0.15, min(0.75, round(s.sfx_volume + float(adj.get("sfx_volume_delta", 0)), 2)))
        if adj.get("words_per_caption_override") in (1, 2, 3):
            s.words_per_caption = adj["words_per_caption_override"]
        if adj.get("prefer_blur_cinema") is True:
            s.layout_no_face = "blur_cinema"
        elif adj.get("prefer_blur_cinema") is False:
            s.layout_no_face = "full_zoom"
        if adj.get("use_memes_override") is not None:
            s.use_memes = bool(adj["use_memes_override"])
        return s

    def record_render(self, audit: dict, used_assets: list[str], clip_name: str) -> None:
        self.data["renders_count"] += 1
        score = float(audit.get("score", 75))
        hist = self.data["history"]
        hist.append({
            "clip": clip_name,
            "score": score,
            "issues": audit.get("issues", []),
            "ts": int(time.time()),
        })
        self.data["history"] = hist[-40:]
        self.data["avg_quality"] = round(sum(x["score"] for x in self.data["history"]) / len(self.data["history"]), 1)

        # Auto-self-tune based on objective critic findings
        adj = self.data["adjustments"]
        issues = set(audit.get("issues", []))
        if "dead_air_high" in issues:
            adj["silence_cut_delta"] = max(-0.45, round(adj["silence_cut_delta"] - 0.12, 2))
        if "low_motion_energy" in issues:
            adj["zoom_strength_delta"] = min(0.08, round(adj["zoom_strength_delta"] + 0.015, 3))
        if "bgm_too_loud" in issues:
            adj["bgm_volume_delta"] = max(-0.06, round(adj["bgm_volume_delta"] - 0.02, 3))
        if "captions_dense" in issues and adj.get("words_per_caption_override") is None:
            adj["words_per_caption_override"] = 2

        for a in used_assets:
            if score >= 85:
                self.data["asset_scores"][a] = min(10, self.data["asset_scores"].get(a, 0) + 1)
        self.save()

    def record_feedback(self, rating: str, tags: list[str], used_assets: list[str], note: str = "") -> dict:
        adj = self.data["adjustments"]
        fc = self.data["feedback_counts"]
        fc[rating] = fc.get(rating, 0) + 1

        if rating == "like":
            for a in used_assets:
                self.data["asset_scores"][a] = min(10, self.data["asset_scores"].get(a, 0) + 2)
        elif rating == "dislike":
            for tag in tags:
                fc[tag] = fc.get(tag, 0) + 1
                if tag == "too_slow":
                    adj["silence_cut_delta"] = max(-0.5, round(adj["silence_cut_delta"] - 0.15, 2))
                    adj["zoom_strength_delta"] = min(0.08, round(adj["zoom_strength_delta"] + 0.02, 3))
                elif tag == "loud_music":
                    adj["bgm_volume_delta"] = max(-0.07, round(adj["bgm_volume_delta"] - 0.025, 3))
                elif tag == "bad_sfx":
                    for a in used_assets:
                        self.data["asset_scores"][a] = self.data["asset_scores"].get(a, 0) - 2
                    adj["sfx_volume_delta"] = max(-0.2, round(adj["sfx_volume_delta"] - 0.05, 2))
                elif tag == "bad_framing":
                    cur = adj.get("prefer_blur_cinema")
                    adj["prefer_blur_cinema"] = True if cur is None else (not cur)
                elif tag == "bad_captions":
                    adj["words_per_caption_override"] = 1 if adj.get("words_per_caption_override") != 1 else 2

        # Extract any "wrong->right" or standalone vocab terms from optional user note
        if note.strip():
            for pair in re.findall(r"([A-Za-z0-9_]+)\s*->\s*([A-Za-z0-9_ ]+)", note):
                self.data["custom_vocab"][pair[0].strip()] = pair[1].strip()
            for tok in re.findall(r"\b[A-Za-z][A-Za-z0-9_]{2,}\b", note):
                if "=" not in note and "->" not in note and tok.lower() not in _FILLER_TOKENS:
                    self.data["custom_vocab"].setdefault(tok, tok)

        self.save()
        return self.summary()

    def add_vocab(self, word: str, replacement: str = "") -> dict:
        w = word.strip()
        if w:
            self.data["custom_vocab"][w] = (replacement.strip() or w)
            self.save()
        return self.summary()

    def remove_vocab(self, word: str) -> dict:
        self.data["custom_vocab"].pop(word, None)
        self.save()
        return self.summary()

    def reset(self) -> dict:
        vocab = self.data.get("custom_vocab", {})
        self.data = self._default()
        self.data["custom_vocab"] = vocab
        self.save()
        return self.summary()

    def is_asset_blocked(self, key: str) -> bool:
        return self.data["asset_scores"].get(key, 0) <= -2

    def pick_asset(self, items: list[Path], pack_dir: Path) -> Path | None:
        if not items:
            return None
        scored = []
        for p in items:
            key = str(p.relative_to(pack_dir)) if pack_dir in p.parents else p.name
            sc = self.data["asset_scores"].get(key, 0)
            if sc <= -2:
                continue
            scored.append((p, max(1, 3 + sc)))
        if not scored:
            return random.choice(items)
        paths, weights = zip(*scored)
        return random.choices(paths, weights=weights, k=1)[0]

    def summary(self) -> dict:
        adj = self.data["adjustments"]
        active_tweaks = []
        if adj["silence_cut_delta"]:
            active_tweaks.append(f"Cut pacing {adj['silence_cut_delta']:+.2f}s")
        if adj["zoom_strength_delta"]:
            active_tweaks.append(f"Zoom energy {adj['zoom_strength_delta']:+.1%}")
        if adj["bgm_volume_delta"]:
            active_tweaks.append(f"Music level {adj['bgm_volume_delta']:+.3f}")
        if adj["words_per_caption_override"]:
            active_tweaks.append(f"Caption chunk: {adj['words_per_caption_override']}w")
        if adj["prefer_blur_cinema"] is True:
            active_tweaks.append("Framing: Cinema Blur")
        elif adj["prefer_blur_cinema"] is False:
            active_tweaks.append("Framing: Full Crop")
        blocked = sum(1 for v in self.data["asset_scores"].values() if v <= -2)
        if blocked:
            active_tweaks.append(f"Blocked bad assets: {blocked}")

        return {
            "renders_count": self.data["renders_count"],
            "avg_quality": self.data["avg_quality"],
            "history": self.data["history"][-12:],
            "active_tweaks": active_tweaks or ["Default Pro Viral tuning (xWe5pEGJ9Sw baseline)"],
            "custom_vocab": self.data["custom_vocab"],
            "feedback_counts": self.data["feedback_counts"],
            "adjustments": adj,
        }


def build_hinglish_prompt(brain: BrainMemory | None = None) -> str:
    vocab_words = []
    if brain:
        vocab_words = [v for v in list(brain.data.get("custom_vocab", {}).values())[:18] if v]
    extra = ", ".join(vocab_words) if vocab_words else "OGSIDEX, clutch, village, smelt, diamond"
    # Mixed Devanagari + English prompt keeps Hindi in Devanagari (cleanly romanizable) while preserving English gaming terms!
    return (
        f"भाई देखो guys, अब देखते हैं क्या scene है यार। कोई बात नहीं, ले लो। "
        f"Smelt हुआ क्या? अपना village हो चुका है। Wait for it! {extra}."
    )


# === REFERENCE YOUTUBE STYLE ANALYZER ===
def _extract_yt_id(url: str) -> str:
    m = re.search(r"(?:[?&]v=|youtu\.be/|/live/|/shorts/)([A-Za-z0-9_-]{6,})", url)
    return m.group(1) if m else re.sub(r"[^A-Za-z0-9_-]", "_", url)[-24:]


def _gemini_style_refine(style: StyleProfile, ref_title: str, stats: dict, api_key: str) -> None:
    if not (api_key and api_key.startswith("AIza")):
        return
    prompt = (
        f"Analyze these measured editing stats from a reference YouTube video titled '{ref_title}': "
        f"{json.dumps(stats)}. Suggest JSON overrides ONLY from keys: "
        f"words_per_caption (1|2|3), silence_cut_sec (0.6..2.0), zoom_strength (0.04..0.18), "
        f"bgm_volume (0.05..0.18), contrast (1.0..1.14), saturation (1.0..1.25), notes (short string). Return ONLY valid JSON."
    )
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode()
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}",
        data=body,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        txt = data["candidates"][0]["content"]["parts"][0]["text"]
        m = re.search(r"\{.*\}", txt, re.S)
        if m:
            overrides = json.loads(m.group(0))
            for k in ("words_per_caption", "silence_cut_sec", "zoom_strength", "bgm_volume", "contrast", "saturation", "notes"):
                if k in overrides and overrides[k] is not None:
                    setattr(style, k, overrides[k])
    except Exception:
        pass


def analyze_reference_style(
    ref_url: str,
    clips_root: Path,
    ytdlp_cmd: list[str],
    base_preset: str = "pro_viral",
    gemini_key: str = "",
) -> StyleProfile:
    """Download an optional reference YouTube Short/video and extract its editing DNA."""
    style = get_preset(base_preset)
    ref_url = (ref_url or "").strip()
    if not ref_url:
        return style

    vid_id = _extract_yt_id(ref_url)
    cache_dir = clips_root / "_styles" / vid_id
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_json = cache_dir / "style_profile.json"

    if cache_json.exists():
        try:
            saved = json.loads(cache_json.read_text(encoding="utf-8"))
            for k, v in saved.items():
                if hasattr(style, k):
                    setattr(style, k, v)
            return style
        except (OSError, ValueError):
            pass

    ref_mp4 = cache_dir / "reference.mp4"
    ref_title = vid_id
    if not ref_mp4.exists():
        try:
            res = subprocess.run(
                ytdlp_cmd + ["--skip-download", "--print", "%(title)s", "--", ref_url],
                capture_output=True, encoding="utf-8", errors="replace", timeout=45,
            )
            if res.returncode == 0 and res.stdout.strip():
                ref_title = res.stdout.strip().splitlines()[0][:80]
        except Exception:
            pass
        subprocess.run(
            ytdlp_cmd + [
                "-f", "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
                "--merge-output-format", "mp4",
                "--download-sections", "*0-90",
                "-o", str(ref_mp4), "--", ref_url,
            ],
            check=True, timeout=180,
        )

    # 1. Probe FPS & resolution
    p_out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height,r_frame_rate:format=duration", "-of", "json", str(ref_mp4)],
        capture_output=True, encoding="utf-8", check=True,
    ).stdout
    pj = json.loads(p_out)
    st = pj["streams"][0]
    dur = min(90.0, float(pj["format"]["duration"]))
    num, _, den = st["r_frame_rate"].partition("/")
    fps = round(float(num) / float(den or 1))
    # Keep smooth 60fps output even if reference Short was uploaded at 30fps
    style.fps = 60 if fps >= 24 else 30

    # 2. Sample frames to detect split-screen boundary, blur bars, and color grade
    sample_png = cache_dir / "sample.png"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-ss", f"{min(2.0, dur * 0.2):.2f}", "-i", str(ref_mp4),
         "-frames:v", "1", "-vf", "scale=540:960:force_original_aspect_ratio=decrease", str(sample_png)],
        check=True,
    )
    im = np.array(Image.open(sample_png).convert("RGB"), dtype=np.float32)
    h_im, w_im, _ = im.shape
    row_diff = np.abs(im[1:] - im[:-1]).mean(axis=(1, 2))
    # Search middle band (35%..72% height) for a sharp horizontal split boundary
    lo_y, hi_y = int(h_im * 0.35), int(h_im * 0.72)
    mid_slice = row_diff[lo_y:hi_y]
    split_detected = False
    if len(mid_slice) and float(mid_slice.max()) > max(28.0, float(np.median(row_diff)) * 3.5):
        best_y = lo_y + int(np.argmax(mid_slice))
        style.split_ratio = round(best_y / h_im, 2)
        style.face_layout = "game_top"
        style.caption_y_split = round(min(0.68, max(0.45, style.split_ratio - 0.02)), 3)
        split_detected = True

    # Detect color saturation & contrast from HSV/luma spread
    hsv = np.array(Image.open(sample_png).convert("HSV"), dtype=np.float32)
    sat_mean = float(hsv[:, :, 1].mean()) / 255.0
    val_std = float(hsv[:, :, 2].std()) / 255.0
    style.saturation = round(min(1.24, max(1.04, 1.05 + (sat_mean - 0.25) * 0.35)), 2)
    style.contrast = round(min(1.12, max(1.02, 1.02 + (val_std - 0.18) * 0.25)), 2)

    # 3. Measure scene cuts & pacing cadence
    sc_proc = subprocess.run(
        ["ffmpeg", "-i", str(ref_mp4), "-vf", "select='gt(scene,0.18)',showinfo", "-f", "null", "-"],
        capture_output=True, encoding="utf-8", errors="replace",
    )
    cuts = re.findall(r"pts_time:([0-9.]+)", sc_proc.stderr or "")
    cuts_per_min = len(cuts) / max(0.2, dur / 60.0)

    # 4. Measure silence cadence
    sil_proc = subprocess.run(
        ["ffmpeg", "-i", str(ref_mp4), "-af", "silencedetect=noise=-34dB:d=0.35", "-f", "null", "-"],
        capture_output=True, encoding="utf-8", errors="replace",
    )
    sil_durs = [float(x) for x in re.findall(r"silence_duration:\s*([0-9.]+)", sil_proc.stderr or "")]
    dead_air_ratio = sum(sil_durs) / max(1.0, dur)

    if cuts_per_min >= 18 or dead_air_ratio < 0.08:
        style.silence_cut_sec = 0.75
        style.zoom_pulse_every = 3.6
        style.zoom_strength = 0.14
        style.words_per_caption = 1
    elif cuts_per_min >= 8 or dead_air_ratio < 0.16:
        style.silence_cut_sec = 1.05
        style.zoom_pulse_every = 5.0
        style.zoom_strength = 0.11
        style.words_per_caption = 2
    else:
        style.silence_cut_sec = 1.35
        style.zoom_pulse_every = 6.5
        style.zoom_strength = 0.08
        style.words_per_caption = 2

    style.source_url = ref_url
    style.label = f"Inspired by: {ref_title[:36]}"
    style.notes = (
        f"Auto-extracted from {ref_title}: {style.fps}fps, "
        f"{'split ' + str(int(style.split_ratio * 100)) + '%/' + str(int((1 - style.split_ratio) * 100)) + '%' if split_detected else 'cinema/vertical'}, "
        f"{cuts_per_min:.1f} cuts/min, dead-air {dead_air_ratio:.0%}, {style.words_per_caption}w captions."
    )

    stats = {
        "fps": style.fps, "split_detected": split_detected, "split_ratio": style.split_ratio,
        "cuts_per_min": round(cuts_per_min, 1), "dead_air_ratio": round(dead_air_ratio, 3),
        "sat_mean": round(sat_mean, 2), "val_std": round(val_std, 2),
    }
    _gemini_style_refine(style, ref_title, stats, gemini_key)
    cache_json.write_text(json.dumps(asdict(style), indent=2), encoding="utf-8")
    return style


# === SMART EDITING PACK SCANNER ===
def _probe_duration(path: Path) -> float:
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
            capture_output=True, encoding="utf-8", timeout=5,
        ).stdout.strip()
        return float(out)
    except Exception:
        return 0.0


def _has_green_screen(video_path: Path) -> bool:
    """Inspect a single frame of an overlay video to see if it has a green-screen background."""
    try:
        raw = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(video_path), "-frames:v", "1",
             "-vf", "scale=32:32", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            capture_output=True, timeout=5,
        ).stdout
        if len(raw) < 32 * 32 * 3:
            return False
        arr = np.frombuffer(raw[:32 * 32 * 3], dtype=np.uint8).reshape(32, 32, 3)
        corners = np.vstack([arr[0, :6], arr[0, -6:], arr[-1, :6], arr[-1, -6:]])
        r, g, b = corners[:, 0].mean(), corners[:, 1].mean(), corners[:, 2].mean()
        return bool(g > 135 and g > r * 1.35 and g > b * 1.35)
    except Exception:
        return False


def scan_editing_pack(pack_dir: Path, clips_root: Path | None = None) -> dict:
    """Smart filtered pack scanner: categorizes BGM, whooshes, emotion/meme SFX & keyed overlays."""
    assets: dict = {
        "music": [],
        "sfx_whoosh": [],
        "sfx_emotions": {"shock": [], "fail": [], "funny": [], "hype": [], "general": []},
        "memes": [],
    }
    if not pack_dir.is_dir():
        return assets

    whoosh_re = re.compile(r"whoosh|swoosh|riser|swish|sweep", re.I)
    skip_re = re.compile(r"percus|loop|stem|click|tick|ui_|silent|gear|steampunk|ambien|dial-up", re.I)

    emo_rules = {
        "shock": re.compile(r"fah+|shock|ultra.?instinct|taco|bong|scream|anger|wow|explosion|boom|impact|dark.?drop|rizz|windows.?xp|sus|vine|nani", re.I),
        "fail": re.compile(r"fah+|wrong|disappoint|trumpet|awkward|cricket|die|error|bonk|bruh|ghar|quack|sheep|sad|fail|oof", re.I),
        "funny": re.compile(r"fah+|quack|bonk|cartoon|gag|joke|cuckoo|goat|awkward|pop|boing|rizz|funny|meme|g\.quing|j_quing", re.I),
        "hype": re.compile(r"power.?up|plus.?point|achievement|coin|shine|boost|ding|correct|punch|riser|victory|reward|level", re.I),
    }

    # Priority folders first (My Favorite Ones, MEME, SOUN EFFECT)
    priority_files, other_files = [], []
    for p in pack_dir.rglob("*"):
        if not p.is_file() or (clips_root and clips_root in p.parents):
            continue
        rel = str(p.relative_to(pack_dir)).lower()
        if re.search(r"favorite|meme|\\soun effect|/soun effect", rel):
            priority_files.append(p)
        else:
            other_files.append(p)

    for p in priority_files + other_files:
        ext = p.suffix.lower()
        rel = str(p.relative_to(pack_dir)).lower()
        name_l = p.name.lower()
        sz = p.stat().st_size

        is_fav_or_meme_sfx = bool(re.search(r"favorite|meme|sfx|soun|effect", rel))
        is_music_dir = bool(re.search(r"music|bgm|song|theme|track|beat|chill|popular", rel))

        if ext in {".mp3", ".wav", ".m4a", ".ogg"}:
            if is_music_dir and not re.search(r"favorite|sfx|meme", rel) and sz > 120_000:
                if not re.search(r"\\copyright\\|/copyright/", rel):
                    assets["music"].append(p)
            elif is_fav_or_meme_sfx:
                if sz < 10_000 or sz > 1_400_000 or skip_re.search(name_l):
                    continue
                if whoosh_re.search(name_l):
                    assets["sfx_whoosh"].append(p)
                    continue
                matched = False
                for emo, rx in emo_rules.items():
                    if rx.search(name_l):
                        assets["sfx_emotions"][emo].append(p)
                        matched = True
                if not matched and (re.search(r"favorite|meme", rel) or len(assets["sfx_emotions"]["general"]) < 50):
                    assets["sfx_emotions"]["general"].append(p)
            elif sz > 250_000 and not re.search(r"\\copyright\\|/copyright/", rel):
                assets["music"].append(p)

        elif ext in {".mp4", ".mov", ".webm", ".gif"} and re.search(r"meme|vfx|overlay|reaction", rel):
            if 40_000 < sz < 6_000_000:
                assets["memes"].append(p)
                # Short funny video memes like duck-quack / mujhe-apne-ghar-jana-hai double as meme audio SFX!
                if ext in {".mp4", ".webm"} and sz < 700_000 and re.search(r"quack|ghar|sheep|fah|bruh|vine|funny", name_l):
                    assets["sfx_emotions"]["funny"].append(p)
                    assets["sfx_emotions"]["fail"].append(p)

    return assets


def detect_emotion_sfx_events(
    words: list[dict],
    paced_moment: float,
    paced_dur: float,
    assets: dict,
    brain: BrainMemory | None,
    pack_dir: Path,
) -> list[tuple[float, str, Path]]:
    """Choose emotion-matched SFX & meme sounds synced to speech & climax moments."""
    emo_kw = {
        "fail": {"mar", "gaya", "dead", "die", "fail", "bekar", "chhi", "galat", "khatam", "rip", "noob", "chhod", "bhaag", "damage", "nahi", "lose", "loss", "sorry"},
        "shock": {"kya", "omg", "wtf", "kaise", "shock", "hacker", "baap", "khatarnak", "zeher", "gazab", "abe", "arre", "wait", "ayyo", "bruh", "hell", "bro"},
        "funny": {"haha", "lol", "maza", "funny", "pagal", "joker", "sasta", "troll", "bakwas", "creeper", "tim", "cheese", "bombardino", "chimpanzini"},
        "hype": {"clutch", "win", "jeete", "smelt", "diamond", "netherite", "power", "done", "gg", "easy", "op", "pro", "goat", "boom", "yes", "lets", "go"},
    }
    emo_buckets = assets.get("sfx_emotions", {})

    def pick_for(emo: str, used_paths: set[Path]) -> Path | None:
        pool = [p for p in (emo_buckets.get(emo) or []) if p not in used_paths]
        if not pool:
            pool = [p for p in (emo_buckets.get("shock", []) + emo_buckets.get("general", [])) if p not in used_paths]
        if not pool:
            return None
        return brain.pick_asset(pool, pack_dir) if brain else random.choice(pool)

    events: list[tuple[float, str, Path]] = []
    used_paths: set[Path] = set()
    used_times: list[float] = []

    # 1) Intro whoosh on hook reveal
    whooshes = assets.get("sfx_whoosh") or []
    if whooshes:
        wh = brain.pick_asset(whooshes, pack_dir) if brain else random.choice(whooshes)
        if wh:
            events.append((0.05, "whoosh", wh))
            used_paths.add(wh)

    # 2) Climax emotion SFX (infer emotion from words near paced_moment)
    near_climax = {re.sub(r"[^a-z]", "", w["w"].lower()) for w in words if abs(w["s"] - paced_moment) <= 2.5}
    climax_emo = "shock"
    for emo, kws in emo_kw.items():
        if near_climax & kws:
            climax_emo = emo
            break
    climax_sfx = pick_for(climax_emo, used_paths)
    if climax_sfx and paced_moment > 0.6:
        events.append((paced_moment, climax_emo, climax_sfx))
        used_paths.add(climax_sfx)
        used_times.append(paced_moment)

    # 3) Up to 2 additional emotion-synced meme/SFX hits on spoken triggers (>= 3.4s apart)
    for w in words:
        if len(used_times) >= 3:
            break
        t = w["s"]
        if t < 1.2 or t > paced_dur - 1.2:
            continue
        if any(abs(t - ut) < 3.4 for ut in used_times):
            continue
        tok = re.sub(r"[^a-z]", "", w["w"].lower())
        for emo, kws in emo_kw.items():
            if tok in kws:
                p = pick_for(emo, used_paths)
                if p:
                    events.append((t, emo, p))
                    used_paths.add(p)
                    used_times.append(t)
                break

    return sorted(events, key=lambda x: x[0])


# === SMART HOOK & CAPTION BUILDERS ===
def make_smart_hook(
    words: list[dict],
    peak: float,
    custom_hook: str = "",
    why: list[str] | None = None,
    style: StyleProfile | None = None,
    gemini_key: str = "",
) -> str:
    if custom_hook and custom_hook.strip():
        return re.sub(r"\s+", " ", custom_hook.strip())[:60]

    # Collect coherent words around the climax or clip start (clean ASCII only)
    near = [w["w"] for w in words if peak - 2.0 <= w["s"] <= peak + 5.5]
    if len(near) < 3:
        near = [w["w"] for w in words[:10]]
    clean_words = [re.sub(r"[^\w'!?-]", "", w) for w in near]
    clean_words = [w for w in clean_words if w and w.lower() not in _FILLER_TOKENS]

    if (gemini_key and gemini_key.startswith("AIza")) and len(clean_words) >= 3:
        transcript_snippet = " ".join(clean_words[:20])
        prompt = (
            f"Write ONE punchy 4-to-7 word viral YouTube Shorts title card in natural Hinglish or English "
            f"for this gaming clip moment: '{transcript_snippet}'. "
            f"No hashtags, no emojis, no quotes. Title Case."
        )
        try:
            body = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode()
            req = urllib.request.Request(
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={gemini_key}",
                data=body,
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=6) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            line = data["candidates"][0]["content"]["parts"][0]["text"].strip().splitlines()[0]
            line = re.sub(r"[\"'#*]", "", line).strip()
            if 2 <= len(line.split()) <= 8:
                return line[:56]
        except Exception:
            pass

    max_w = style.hook_max_words if style else 7
    split_near = " ".join(near).split()
    if len(clean_words) >= 3:
        # Stop cleanly at sentence end if one appears after >= 3 words
        picked = []
        for idx, tok in enumerate(split_near[:max_w + 2]):
            clean_tok = re.sub(r"[^A-Za-z0-9'!?.,-]", "", tok)
            if not clean_tok:
                continue
            picked.append(clean_tok.rstrip(".,"))
            if idx >= 2 and re.search(r"[.!?]$", tok):
                break
            if len(picked) >= max_w:
                break
        if len(picked) >= 3:
            text = " ".join(picked)
            return text[0].upper() + text[1:]

    why_set = set(why or [])
    if "reaction" in why_set or "chat" in why_set:
        return "Wait For That Reaction..."
    if "retention" in why_set:
        return "Most Replayed Moment!"
    return "Watch Until The End..."


def _get_hook_font(size: int, base_dir: Path | None = None):
    bdir = base_dir or Path(".")
    candidates = [
        os.environ.get("CLIP_FONT", ""),
        str(bdir / "fonts" / "BurbankBigCondensed-Black.otf.ttf"),
        str(bdir / "Montserrat.ttf"),
        r"C:\Windows\Fonts\segoeuib.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\trebucbd.ttf",
        r"C:\Windows\Fonts\impact.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    for path in candidates:
        if path and os.path.exists(path):
            f = ImageFont.truetype(path, size)
            try:
                f.set_variation_by_axes([800])
            except Exception:
                pass
            return f
    return ImageFont.load_default(size)


def make_hook_card_png(hook_text: str, out_png: Path, base_dir: Path | None = None) -> None:
    """Create a crisp modern white viral Short title card (like xWe5pEGJ9Sw)."""
    clean = re.sub(r"[^\w\s'!?.,-]", "", hook_text).strip() or "Watch Until The End..."
    im = Image.new("RGBA", (W, 380), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f = _get_hook_font(54, base_dir)

    def tw(txt: str) -> int:
        b = d.textbbox((0, 0), txt, font=f)
        return b[2] - b[0]

    lines, cur = [], ""
    for word in clean.split():
        test = (cur + " " + word).strip()
        if tw(test) > 820 and cur:
            lines.append(cur)
            cur = word
        else:
            cur = test
    lines = [ln for ln in (lines + [cur]) if ln][:3]

    line_h = 68
    bw = min(W - 60, max(tw(ln) for ln in lines) + 84)
    bh = line_h * len(lines) + 46
    x0, y0 = (W - bw) // 2, 34

    shadow = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle([x0 + 4, y0 + 12, x0 + bw + 4, y0 + bh + 12], 28, fill=(0, 0, 0, 145))
    im.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(12)))
    d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], 28, fill=(255, 255, 255, 248))

    for i, ln in enumerate(lines):
        d.text(((W - tw(ln)) // 2, y0 + 20 + i * line_h), ln, font=f, fill=(18, 18, 24))
    im.save(out_png)


def _fmt_ass_time(t: float) -> str:
    t = max(0.0, t)
    h = int(t // 3600)
    m = int(t % 3600 // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _esc_ass(txt: str) -> str:
    return txt.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def build_ass_captions(
    words: list[dict],
    out_ass: Path,
    style: StyleProfile,
    margin_v: int,
    dur: float,
) -> int:
    """Generate animated pop-in ASS captions (1-2 punchy words per beat, active yellow highlight)."""
    chunk_n = max(1, min(3, style.words_per_caption))
    groups, cur = [], []
    for w in words:
        if cur and (len(cur) >= chunk_n or w["s"] - cur[-1]["e"] > 0.40 or cur[-1].get("end")):
            groups.append(cur)
            cur = []
        cur.append(w)
    if cur:
        groups.append(cur)

    display_fonts = {"luckiest guy", "komika axis", "burbank big condensed", "impacted", "obelixpro"}
    bold_flag = 0 if style.caption_font.lower() in display_fonts else -1

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {W}\n"
        f"PlayResY: {H}\n"
        "WrapStyle: 2\n"
        "ScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Cap,{style.caption_font},{style.caption_size},&H00{style.caption_base_hex},"
        f"&H00{style.caption_active_hex},&H0008080C,&HA0000000,{bold_flag},0,0,0,100,100,2,0,1,8,5,2,50,50,{margin_v},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )

    lines = []
    for gi, grp in enumerate(groups):
        next_grp_start = groups[gi + 1][0]["s"] if gi + 1 < len(groups) else dur
        for i, w in enumerate(grp):
            st = max(0.0, w["s"])
            en = grp[i + 1]["s"] if i + 1 < len(grp) else min(w["e"] + 0.25, next_grp_start, dur)
            en = max(en, st + 0.08)
            if st >= dur:
                continue
            anim = r"{\fscx86\fscy86\t(0,65,\fscx108\fscy108)\t(65,130,\fscx100\fscy100)}" if style.caption_pop else ""
            parts = []
            for j, tok in enumerate(grp):
                t_esc = _esc_ass(tok["w"])
                if j == i:
                    parts.append(rf"{{\c&H00{style.caption_active_hex}&}}{t_esc}")
                else:
                    parts.append(rf"{{\c&H00{style.caption_base_hex}&}}{t_esc}")
            lines.append(f"Dialogue: 0,{_fmt_ass_time(st)},{_fmt_ass_time(en)},Cap,,0,0,0,,{anim}{' '.join(parts)}")

    out_ass.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    return len(lines)


# === SMART JUMP-CUT PACING ===
def compute_pace_plan(
    section_mp4: Path,
    dur: float,
    moment: float,
    words: list[dict],
    style: StyleProfile,
) -> tuple[list[tuple[float, float]], list[dict], float, float]:
    """Trim dead-air gaps > silence_cut_sec while preserving speech & climax moment."""
    if not style.smart_jump_cuts or dur < 14.0:
        return [(0.0, dur)], words, moment, dur

    # Read 16k mono audio from section_mp4 to measure energy every 0.1s
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(section_mp4), "-vn", "-ac", "1", "-ar", "16000",
         "-t", f"{dur:.3f}", "-f", "s16le", "-"],
        capture_output=True,
    ).stdout
    if len(raw) < 3200:
        return [(0.0, dur)], words, moment, dur

    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    step = 1600  # 0.1s bins
    n_bins = len(samples) // step
    if n_bins < 40:
        return [(0.0, dur)], words, moment, dur

    rms = np.array([20 * math.log10(float(np.sqrt(np.mean(samples[i * step:(i + 1) * step] ** 2))) + 1e-6)
                    for i in range(n_bins)])
    med_rms = float(np.median(rms))
    active = np.zeros(n_bins, dtype=bool)

    # Mark bins covered by speech (+/- 0.25s) or climax (+/- 1.6s) or loud audio spikes
    for i in range(n_bins):
        t_bin = i * 0.1
        if abs(t_bin - moment) <= 1.4 or t_bin < 0.8:
            active[i] = True
        elif rms[i] > med_rms - 3.0 and rms[i] > -34.0:
            active[i] = True

    for w in words:
        b0 = max(0, int((w["s"] - 0.22) * 10))
        b1 = min(n_bins, int((w["e"] + 0.22) * 10) + 1)
        active[b0:b1] = True

    # Find dead-air runs longer than silence_cut_sec
    min_dead_bins = max(5, int(style.silence_cut_sec * 10))
    keep_pad = max(1, int(style.keep_breath_sec * 10))
    cuts = []
    i = 0
    while i < n_bins:
        if not active[i]:
            j = i
            while j < n_bins and not active[j]:
                j += 1
            if j - i >= min_dead_bins:
                c0 = (i + keep_pad) * 0.1
                c1 = (j - keep_pad) * 0.1
                if c1 - c0 >= 0.45:
                    cuts.append((c0, c1))
            i = j
        else:
            i += 1

    if not cuts:
        return [(0.0, dur)], words, moment, dur

    # Build kept intervals; ensure total kept duration stays >= 11s
    kept, cursor = [], 0.0
    for c0, c1 in cuts:
        if c0 > cursor + 0.05:
            kept.append((cursor, c0))
        cursor = c1
    if dur > cursor + 0.05:
        kept.append((cursor, dur))

    new_dur = sum(b - a for a, b in kept)
    # Trim trailing dead air cleanly after last speech/climax
    last_active_t = max([moment + 1.4] + [w["e"] + 0.55 for w in words])
    if dur - last_active_t > 1.2 and kept:
        a_last, b_last = kept[-1]
        if last_active_t > a_last + 0.6 and last_active_t < b_last:
            kept[-1] = (a_last, last_active_t)
            new_dur = sum(b - a for a, b in kept)

    if new_dur < 11.0 or len(kept) < 1:
        return [(0.0, dur)], words, moment, dur

    def remap(t: float) -> float:
        acc = 0.0
        for a, b in kept:
            if t <= a:
                return acc
            if t <= b:
                return acc + (t - a)
            acc += (b - a)
        return acc

    remapped_words = []
    for w in words:
        # Keep words whose midpoint falls inside a kept segment
        mid = 0.5 * (w["s"] + w["e"])
        if any(a - 0.05 <= mid <= b + 0.05 for a, b in kept):
            ns, ne = remap(w["s"]), remap(w["e"])
            if ne <= ns:
                ne = ns + 0.12
            remapped_words.append({**w, "s": round(ns, 3), "e": round(ne, 3)})

    return kept, remapped_words, remap(moment), new_dur


# === PRO 60FPS VIDEO + AUDIO RENDERER ===
def render_pro_vertical_clip(
    section_mp4: Path,
    sec_start: float,
    dur: float,
    moment: float,
    words_all: list[dict],
    hook_text: str,
    out_mp4: Path,
    assets: dict,
    face_box: list[int] | None = None,
    style: StyleProfile | None = None,
    brain: BrainMemory | None = None,
    pack_dir: Path | None = None,
    progress_cb=None,
    preview_path: str | None = None,
) -> dict:
    """Render a 1080x1920 60fps pro YouTube Short and return render metadata + audit."""
    style = style or StyleProfile()
    base_dir = out_mp4.parents[2] if len(out_mp4.parents) >= 3 else out_mp4.parent

    # Probe source
    p_out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height:format=duration", "-of", "json", str(section_mp4)],
        capture_output=True, encoding="utf-8", check=True,
    ).stdout
    pj = json.loads(p_out)
    src_w, src_h, src_dur = pj["streams"][0]["width"], pj["streams"][0]["height"], float(pj["format"]["duration"])
    dur = min(dur, src_dur)
    moment = min(max(0.6, moment), max(0.6, dur - 1.5))

    wk = out_mp4.parent / f"{out_mp4.stem}_work"
    wk.mkdir(parents=True, exist_ok=True)

    # Filter & clean words relative to sec_start
    clip_words = []
    for w in words_all:
        if not sec_start - 0.05 <= w["s"] < sec_start + dur:
            continue
        raw_txt = w["w"].strip()
        ws = max(0.0, w["s"] - sec_start)
        we = max(ws + 0.08, min(dur, w["e"] - sec_start))
        if we - ws > 0.72:
            ws = max(ws, we - 0.55)
        sub_tokens = [re.sub(r"[^A-Za-z0-9'!?*-]", "", t).upper() for t in raw_txt.split()]
        sub_tokens = [t for t in sub_tokens if t and t.lower() not in _FILLER_TOKENS]
        if sub_tokens:
            step_t = (we - ws) / len(sub_tokens)
            for idx_s, txt in enumerate(sub_tokens):
                clip_words.append({
                    "w": txt,
                    "s": round(ws + idx_s * step_t, 3),
                    "e": round(ws + (idx_s + 1) * step_t, 3),
                    "end": (idx_s == len(sub_tokens) - 1) and bool(re.search(r"[.!?]$", raw_txt)),
                })

    # Smart jump-cut pacing
    kept_segs, clip_words, paced_moment, paced_dur = compute_pace_plan(
        section_mp4, dur, moment, clip_words, style,
    )

    # Determine layout & vertical placement
    use_split = bool(face_box)
    if use_split:
        cap_y_px = int(H * style.caption_y_split)
        hook_y_px = style.hook_y_split
        layout_used = f"split_{style.face_layout}"
    elif style.layout_no_face == "full_zoom":
        cap_y_px = int(H * style.caption_y_full)
        hook_y_px = style.hook_y_full
        layout_used = "full_zoom"
    else:
        cap_y_px = int(H * style.caption_y_cinema)
        hook_y_px = style.hook_y_cinema
        layout_used = "blur_cinema"

    margin_v = max(160, min(H - 220, H - cap_y_px))
    ass_file = wk / "captions.ass"
    cap_count = build_ass_captions(clip_words, ass_file, style, margin_v, paced_dur)

    hook_png = wk / "hook.png"
    make_hook_card_png(hook_text, hook_png, base_dir=base_dir)

    # Pick curated BGM, emotion-matched SFX/meme audio & visual meme via BrainMemory
    used_assets: list[str] = []
    p_dir = pack_dir or Path(".")
    bgm = brain.pick_asset(assets.get("music", []), p_dir) if brain else (random.choice(assets["music"]) if assets.get("music") else None)
    sfx_events = detect_emotion_sfx_events(clip_words, paced_moment, paced_dur, assets, brain, p_dir) if style.use_sfx else []
    meme = None
    if style.use_memes and assets.get("memes") and paced_dur > 8.0:
        meme = brain.pick_asset(assets["memes"], p_dir) if brain else random.choice(assets["memes"])

    for a in [bgm, meme, *[ev[2] for ev in sfx_events]]:
        if a:
            used_assets.append(str(a.relative_to(p_dir)) if p_dir in a.parents else a.name)

    # Build FFmpeg inputs
    inputs = ["-i", str(section_mp4), "-loop", "1", "-t", f"{paced_dur:.3f}", "-i", str(hook_png)]
    idx = 2
    bgm_in = meme_in = None
    sfx_inputs: list[tuple[int, float, str]] = []
    if bgm:
        inputs += ["-stream_loop", "-1", "-i", str(bgm)]
        bgm_in, idx = idx, idx + 1
    for t_ev, emo, sfx_path in sfx_events:
        inputs += ["-vn", "-i", str(sfx_path)]
        sfx_inputs.append((idx, t_ev, emo))
        idx += 1
    if meme:
        inputs += ["-i", str(meme)]
        meme_in, idx = idx, idx + 1

    # Filter graph: 1) Build paced [v_raw] and [a_raw] at target FPS
    fc = []
    if len(kept_segs) == 1:
        a0, b0 = kept_segs[0]
        fc.append(f"[0:v]trim={a0:.3f}:{b0:.3f},setpts=PTS-STARTPTS,fps={style.fps}[v_raw]")
        fc.append(f"[0:a]atrim={a0:.3f}:{b0:.3f},asetpts=PTS-STARTPTS,aresample=48000[a_raw]")
    else:
        seg_tags = []
        for k, (a0, b0) in enumerate(kept_segs):
            fc.append(f"[0:v]trim={a0:.3f}:{b0:.3f},setpts=PTS-STARTPTS,fps={style.fps}[vs{k}]")
            fc.append(f"[0:a]atrim={a0:.3f}:{b0:.3f},asetpts=PTS-STARTPTS,aresample=48000[as{k}]")
            seg_tags.append(f"[vs{k}][as{k}]")
        fc.append(f"{''.join(seg_tags)}concat=n={len(kept_segs)}:v=1:a=1[v_raw][a_raw]")

    # Optional outer window-bar trim (removes top/bottom 3% stream borders)
    if style.trim_window_bar and not use_split:
        fc.append("[v_raw]crop=iw*0.96:ih*0.93:iw*0.02:ih*0.04[v_clean]")
    else:
        fc.append("[v_raw]null[v_clean]")

    # Continuous Zoom-In & Zoom-Out wave + intro zoom-in + climax punch-in/out (always >= 1.0)
    amp = max(0.10, style.zoom_strength)
    period = max(4.0, style.zoom_pulse_every)
    wave = f"{amp * 0.42:.3f}*(1-cos(2*PI*t/{period:.2f}))"
    intro = f"{amp * 0.75:.3f}*exp(-pow(t-0.75,2)/0.38)"
    climax = f"{amp * 1.15:.3f}*exp(-pow(t-{paced_moment:.2f},2)/0.32)"
    z_expr = f"1+{wave}+{intro}+{climax}"

    def fill_filter(w_: int, h_: int) -> str:
        return f"scale={w_}:{h_}:force_original_aspect_ratio=increase:flags=lanczos,crop={w_}:{h_},setsar=1"

    def smooth_zoom_block(w_: int, h_: int, z_str: str) -> str:
        return (f"scale=w='trunc({w_}*({z_str})/2)*2':h='trunc({h_}*({z_str})/2)*2':eval=frame:flags=bicubic,"
                f"crop={w_}:{h_}:(iw-{w_})/2:(ih-{h_})/2,setsar=1")

    # 2) Layout composition
    if use_split:
        full_w = int(round(src_w * 1080 / src_h / 2)) * 2
        fx, fy, fw, fh = face_box  # type: ignore[misc]
        fw, fh = max(16, min(fw, full_w)), max(16, min(fh, 1080))
        fx, fy = max(0, min(fx, full_w - fw)), max(0, min(fy, 1080 - fh))

        top_h = int(round(H * style.split_ratio / 2)) * 2
        bot_h = H - top_h
        game_h, face_h = (top_h, bot_h) if style.face_layout == "game_top" else (bot_h, top_h)

        fc.append(f"[v_clean]scale={full_w}:1080:flags=lanczos,split=2[v_g0][v_f0]")
        fc.append(f"[v_g0]{fill_filter(W, game_h)},{smooth_zoom_block(W, game_h, z_expr)}[game]")
        face_z = f"1+{amp * 0.75:.3f}*exp(-pow(t-{paced_moment:.2f},2)/0.25)"
        fc.append(f"[v_f0]crop={fw}:{fh}:{fx}:{fy},{fill_filter(W, face_h)},{smooth_zoom_block(W, face_h, face_z)}[face]")
        stack_in = "[game][face]" if style.face_layout == "game_top" else "[face][game]"
        fc.append(f"{stack_in}vstack,drawbox=x=0:y={top_h - 2}:w={W}:h=4:color=0x111118@0.95:t=fill[v_base]")

    elif style.layout_no_face == "blur_cinema":
        # Full-width sharp gameplay box (3:2 = 1080x720) so hotbar/HUD stays completely visible
        fg_w = W
        fg_h = 720
        fg_y = 480                           # leaves 0..480 for Hook Card and 1200..1920 for Captions
        fc.append("[v_clean]split=2[v_bg0][v_fg0]")
        fc.append(f"[v_bg0]{fill_filter(W, H)},gblur=sigma=28,eq=brightness=-0.20:saturation=0.80[v_bg]")
        fc.append(f"[v_fg0]{fill_filter(fg_w, fg_h)},{smooth_zoom_block(fg_w, fg_h, z_expr)}[v_fg]")
        fc.append(f"[v_bg][v_fg]overlay=0:{fg_y}:shortest=1,drawbox=x=0:y={fg_y}:w={W}:h=3:color=white@0.12:t=fill,"
                  f"drawbox=x=0:y={fg_y + fg_h - 3}:w={W}:h=3:color=white@0.12:t=fill[v_base]")

    else:
        fc.append(f"[v_clean]{fill_filter(W, H)},{smooth_zoom_block(W, H, z_expr)}[v_base]")

    # 3) Color grade + sharpen + Hook Card + ASS Captions
    hook_end = min(style.hook_duration, paced_dur * 0.35)
    fc.append(f"[v_base]eq=contrast={style.contrast:.2f}:saturation={style.saturation:.2f}:brightness={style.brightness:.2f},"
              f"unsharp=5:5:{style.sharpen:.2f}[v_graded]")

    fc.append(
        f"[1:v]format=rgba,fade=t=in:st=0:d=0.18:alpha=1,"
        f"fade=t=out:st={max(0.25, hook_end - 0.25):.2f}:d=0.25:alpha=1[hk]"
    )
    fc.append(f"[v_graded][hk]overlay=0:{hook_y_px}:enable='lte(t,{hook_end:.2f})'[v_hk]")
    last_v = "[v_hk]"

    # Optional green-screen keyed meme overlay
    if meme_in is not None and meme is not None:
        m_end = min(paced_dur - 0.4, paced_moment + 2.4)
        key_f = "chromakey=0x00FF00:0.18:0.08," if _has_green_screen(meme) else ""
        fc.append(f"[{meme_in}:v]trim=0:2.4,setpts=PTS-STARTPTS+{paced_moment:.2f}/TB,scale=340:-2,{key_f}format=rgba[mm]")
        fc.append(f"{last_v}[mm]overlay=W-w-36:140:eof_action=pass:enable='between(t,{paced_moment:.2f},{m_end:.2f})'[v_mm]")
        last_v = "[v_mm]"

    ass_esc = str(ass_file.resolve()).replace("\\", "/").replace(":", "\\:")
    fonts_dir = base_dir / "fonts"
    fdir_arg = ""
    if fonts_dir.is_dir():
        fdir_esc = str(fonts_dir.resolve()).replace("\\", "/").replace(":", "\\:")
        fdir_arg = f":fontsdir='{fdir_esc}'"
    if cap_count > 0:
        fc.append(f"{last_v}ass='{ass_esc}'{fdir_arg},format=yuv420p[vout]")
    else:
        fc.append(f"{last_v}format=yuv420p[vout]")

    # 4) Audio Chain: voice polish + sidechain-ducked BGM + emotion-synced SFX/memes + loudnorm
    fc.append("[a_raw]highpass=f=85,acompressor=threshold=-18dB:ratio=2.4:attack=15:release=180,asplit=2[voice][sc]")
    mix_inputs = ["[voice]"]
    if bgm_in is not None:
        fc.append(f"[{bgm_in}:a]atrim=0:{paced_dur:.3f},asetpts=PTS-STARTPTS,aresample=48000,"
                  f"aformat=sample_rates=48000:channel_layouts=stereo,"
                  f"afade=t=in:st=0:d=0.4,afade=t=out:st={max(0.2, paced_dur - 0.6):.2f}:d=0.6,"
                  f"volume={style.bgm_volume:.3f}[bgm_raw]")
        fc.append(f"[bgm_raw][sc]sidechaincompress=threshold=0.028:ratio={style.duck_amount:.1f}:attack=35:release=320[bgm]")
        mix_inputs.append("[bgm]")
    for k_s, (s_idx, t_ev, emo) in enumerate(sfx_inputs):
        ms = int(max(0.02, t_ev) * 1000)
        vol = style.sfx_volume * (0.72 if emo == "whoosh" else 1.0)
        fc.append(
            f"[{s_idx}:a]atrim=0:2.6,asetpts=PTS-STARTPTS,"
            f"aformat=sample_rates=48000:channel_layouts=stereo,"
            f"adelay={ms}:all=1,volume={vol:.2f}[sfx_{k_s}]"
        )
        mix_inputs.append(f"[sfx_{k_s}]")

    mixer = f"amix=inputs={len(mix_inputs)}:duration=first:normalize=0," if len(mix_inputs) > 1 else ""
    fc.append(f"{''.join(mix_inputs)}{mixer}loudnorm=I=-14:TP=-1.0:LRA=9[aout]")

    tmp_out = wk / "out.mp4"
    vmap, extra = "[vout]", []
    if preview_path:
        fc.append("[vout]split=2[vfinal][vp];[vp]fps=2,scale=360:640[vprev]")
        vmap = "[vfinal]"
        extra = ["-map", "[vprev]", "-t", f"{paced_dur:.3f}", "-q:v", "5", "-update", "1", "-f", "image2", preview_path]

    cmd = [
        "ffmpeg", "-v", "error", "-y", *inputs,
        "-filter_complex", ";".join(fc),
        "-map", vmap, "-map", "[aout]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart", "-t", f"{paced_dur:.3f}", str(tmp_out), *extra,
    ]
    if progress_cb:
        progress_cb(cmd, paced_dur)
    else:
        subprocess.run(cmd, check=True)

    tmp_out.replace(out_mp4)
    shutil.rmtree(wk, ignore_errors=True)

    audit = audit_rendered_clip(out_mp4, clip_words, hook_text, dur, paced_dur, kept_segs, style)
    if brain:
        brain.record_render(audit, used_assets, out_mp4.name)

    return {
        "layout": layout_used,
        "fps": style.fps,
        "raw_duration": round(dur, 2),
        "paced_duration": round(paced_dur, 2),
        "jump_cuts": max(0, len(kept_segs) - 1),
        "caption_lines": cap_count,
        "used_assets": used_assets,
        "audit": audit,
    }


# === AUTOMATED QUALITY CRITIC ===
def audit_rendered_clip(
    out_mp4: Path,
    words: list[dict],
    hook_text: str,
    raw_dur: float,
    paced_dur: float,
    kept_segs: list[tuple[float, float]],
    style: StyleProfile,
) -> dict:
    """Inspect the finished Short and score its quality 0-100 across real technical metrics."""
    score = 100
    issues: list[str] = []
    notes: list[str] = []

    # 1. Dead-air check via ffmpeg silencedetect on rendered file
    sil = subprocess.run(
        ["ffmpeg", "-i", str(out_mp4), "-af", "silencedetect=noise=-36dB:d=1.2", "-f", "null", "-"],
        capture_output=True, encoding="utf-8", errors="replace",
    )
    sil_durs = [float(x) for x in re.findall(r"silence_duration:\s*([0-9.]+)", sil.stderr or "")]
    dead_sec = sum(sil_durs)
    if dead_sec > max(2.8, paced_dur * 0.22):
        score -= 15
        issues.append("dead_air_high")
        notes.append(f"Dead air {dead_sec:.1f}s detected (tightening cut threshold)")
    else:
        notes.append(f"Tight pacing ({max(0, len(kept_segs) - 1)} jump cuts)")

    # 2. Caption coverage & quality
    if len(words) < 3:
        score -= 12
        issues.append("low_captions")
        notes.append("Very few spoken words detected")
    elif style.words_per_caption > 2:
        score -= 5
        issues.append("captions_dense")

    # 3. Hook quality
    if hook_text in ("Watch Until The End...", "Wait For That Reaction...", "WAIT FOR IT..."):
        score -= 6
        issues.append("generic_hook")
    elif len(hook_text.split()) >= 3:
        notes.append("Context-aware hook")

    # 4. Audio peak / loudness check
    vol = subprocess.run(
        ["ffmpeg", "-i", str(out_mp4), "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True, encoding="utf-8", errors="replace",
    )
    m_mean = re.search(r"mean_volume:\s*([-\d.]+)\s*dB", vol.stderr or "")
    m_max = re.search(r"max_volume:\s*([-\d.]+)\s*dB", vol.stderr or "")
    mean_db = float(m_mean.group(1)) if m_mean else -16.0
    max_db = float(m_max.group(1)) if m_max else -1.0
    if mean_db < -24.0:
        score -= 10
        issues.append("audio_too_quiet")
    if max_db > -0.2:
        score -= 4
        issues.append("audio_near_clipping")

    # 5. FPS & bitrate check
    pr = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=r_frame_rate,bit_rate", "-of", "json", str(out_mp4)],
        capture_output=True, encoding="utf-8",
    )
    try:
        st = json.loads(pr.stdout)["streams"][0]
        num, _, den = st["r_frame_rate"].partition("/")
        fps_actual = float(num) / float(den or 1)
        if fps_actual < 45 and style.fps >= 50:
            score -= 8
            issues.append("low_fps")
    except Exception:
        pass

    score = max(35, min(100, score))
    return {
        "score": score,
        "issues": issues,
        "notes": notes,
        "dead_air_sec": round(dead_sec, 2),
        "mean_db": round(mean_db, 1),
    }
