OG SIDEX CLIPPER (Windows)

FIRST TIME: Double-click setup.bat, then close the window.
EVERY RUN:  Double-click run_web.bat to open the web studio in your browser (keep the console window open).
            Console-only mode: run.bat
If downloads fail: run update.bat

PROJECT FILES:
  editor.py          -> Dedicated editing module (style presets, Reference YouTube DNA analyzer,
                        60fps cinema/split layouts, jump-cuts, ASS animated captions, audio ducking,
                        quality critic & Self-Learning AI Brain). Edit this file to change editing only!
  og_cidex_studio.py -> Stream downloader, signal ranking, and Whisper Hinglish transcription.
  app.py             -> Local web server (http://127.0.0.1:7860).
  page.html          -> Studio web interface (100% English).

Output clips are saved to: og_sidex_clips\<video id>\04_final_clips

OPTIONAL REFERENCE STYLE URL:
  Paste any YouTube Short or video URL into the "Reference Style Video" box to automatically extract
  its FPS, split-screen ratio, cut pacing, dead-air tolerance, and color profile.

SELF-LEARNING AI BRAIN:
  Scores every clip 0-100, auto-tunes dead-air cutting/zooms/ducking, and learns from your
  Likes/Dislikes and Custom Hinglish Dictionary in og_sidex_clips\_brain\brain.json.
