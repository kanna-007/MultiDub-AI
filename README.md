# PolyDub AI — Multilingual AI Video Dubbing Prototype

A full-stack prototype web application for **multilingual AI video dubbing**, featuring automated source language detection, single-speaker face verification, editable transcripts and translations, speaker voice reference extraction with consent-gated cross-language voice cloning (and explicit fallback choices), background audio preservation, time-locked expression-preserving lip-synchronization, and a synchronized side-by-side comparison player.

---

## 1. 30-Second Clip Processing & Longer Video Handling

- **Long Videos Accepted**: Uploads longer than 30 seconds are **no longer rejected** for duration (only minimum duration `< 2s`, missing video/audio streams, or actual upload file-size limit `200 MB` are rejected — file size is tracked and reported strictly separately from duration).
- **Full-Duration Analysis + First 30s Dubbing**:
  1. `ffprobe` reads and displays the full source video duration (for example: *"This video is 2 minutes long (120.5s). We'll analyze it and process the first 30 seconds."*).
  2. Both the processed video segment (`clip_30s.mp4`) and its extracted speech audio (`extracted_speech.wav`) are trimmed and normalized from the **exact same start time (`0.000s`)** at a locked **constant frame rate (CFR)** with `setpts=PTS-STARTPTS` / `asetpts=PTS-STARTPTS` so smartphone/WhatsApp variable-framerate (VFR) streams cannot drift.
  3. Transcription, translation, dubbing, lip-sync, and final MP4 export operate strictly on that time-locked first <=30s window.
- **Speaker Voice Reference Beyond 30s**: When a video exceeds 30 seconds, the system also scans clean speech audio across the full video (up to 300s) to select the highest-SNR speech window (`voice_reference.wav`) and estimate vocal pitch register for voice preservation.

---

## 2. System Architecture & Modular Adapters

The backend uses **FastAPI** and replaceable stage adapters (`backend/modules/`):

| Stage | Module / Interface | Active Implementation | Notes |
| :--- | :--- | :--- | :--- |
| **Media Prep & Audio Mixing** | `backend/modules/audio/` | **FFmpeg 9.0** (`extractor.py`, `separator.py`, `mixer.py`) | Time-locked 30s CFR trim, 16kHz speech extraction, `-18 dB` band-reject ambient preservation, duration-matched `normalize=0` mixing. |
| **Face Verification** | `backend/modules/face/` | **OpenCV YuNet ONNX** (`verifier.py`) | Checks sampled frames for 1 clearly visible speaker; rejects missing faces (`NO_FACE_DETECTED`) and overlapping speakers (`MULTIPLE_SPEAKERS_DETECTED`). |
| **Voice Reference Selection** | `backend/modules/voice/reference.py` | **SNR & Pitch Profiler** | Selects clearest vocal window across full clip audio and detects active speech start/end spans. |
| **ASR & Language Detection** | `BaseASRAdapter` | **Hybrid ASR** (`whisper_adapter.py`) | Faster-Whisper (`base-int8`) for detection & general ASR; Google Speech Recognition first for Indic languages (`te`, `ta`, `hi`, `kn`, etc.) with Whisper fallback. |
| **Translation** | `BaseTranslationAdapter` | **Multi-Provider Translator** (`deep_translator_adapter.py`) | OpenAI `gpt-4o-mini` (if `OPENAI_API_KEY` set) -> MyMemory API -> `deep-translator` (`GoogleTranslator`) -> offline phrase fallback. |
| **Voice Generation & Cloning** | `BaseVoiceAdapter` | **XTTS-v2 / ElevenLabs / Edge-TTS** (`xtts_adapter.py`, `elevenlabs_adapter.py`, `edge_tts_adapter.py`) | Enforces explicit consent, runtime language & backend cloning checks, and requires explicit user opt-in before using standard synthetic fallback. |
| **Lip-Synchronization** | `BaseLipSyncAdapter` | **Audio-Viseme v4 / Wav2Lip** (`audio_viseme.py`, `wav2lip_adapter.py`) | Exact frame-timestamp energy envelope from final dubbed speech, clip-calibrated openness baseline, smoothed YuNet mouth tracking, and `cv2.remap` jaw/lip warping. |

---

## 3. Supported Language & Voice-Cloning Coverage

The registry (`backend/core/languages.py`) distinguishes between **model-level support** and **runtime configuration** (`ELEVENLABS_API_KEY` or local `Coqui XTTS-v2`). The system never silently swaps a generic voice and labels it a voice match.

### Cross-Language Voice Cloning Supported (15 Core Languages)
Supported when **`ELEVENLABS_API_KEY`** is configured (uses Instant Voice Cloning via `/v1/voices/add` with automatic cleanup) OR when local **`Coqui XTTS-v2`** (`torch` + `TTS` + ~3 GB weights) is installed:
- **English (`en`)**, **Hindi (`hi`)**, **Spanish (`es`)**, **French (`fr`)**, **German (`de`)**, **Italian (`it`)**, **Portuguese (`pt`)**, **Japanese (`ja`)**, **Chinese Mandarin (`zh`)**, **Korean (`ko`)**, **Russian (`ru`)**, **Arabic (`ar`)**, **Dutch (`nl`)**, **Polish (`pl`)**, **Turkish (`tr`)**.
- *Honest fallback control:* If neither `ELEVENLABS_API_KEY` nor local XTTS-v2 is configured in the active environment, the UI states why voice preservation cannot run right now and lets the user explicitly choose whether to proceed with a clearly labeled **Edge-TTS** standard synthetic fallback (pitch-register matched where available).

### Synthetic Voice Fallback Languages (Limited / No Cross-Lingual Cloning)
- **Swedish (`sv`)**, **Indonesian (`id`)**, **Greek (`el`)**: Supported by ElevenLabs Multilingual v2 when an API key is configured, but **not** supported by local Coqui XTTS-v2.
- **Telugu (`te`)**, **Tamil (`ta`)**, **Kannada (`kn`)**, **Vietnamese (`vi`)**: **Not** supported for cross-language voice cloning in Coqui XTTS-v2 or ElevenLabs Multilingual v2. Transcription, translation, synthetic Edge-TTS speech, and lip-sync work end-to-end; users are explicitly shown that voice cloning is unavailable and can choose whether to continue with a standard synthetic voice.

---

## 4. Lip-Sync Design & Remaining Limitations

- **Final Audio Lock**: `JobManager` aligns dubbed speech timing to the original speaker's active onset (`adelay`), fits excess duration (`atempo`), mixes it into `mixed_<lang>.wav` locked to the exact clip length, drives lip animation from `speech_<lang>.wav` on exact `[i / fps, (i + 1) / fps]` audio slices, and muxes that exact `mixed_<lang>.wav` track into `dubbed_<lang>.mp4`.
- **Expression Preservation**: Original eyebrows, eyes, smile, and head motion remain unchanged. Emotion-aware full-face synthesis is treated as future work.
- **CPU Viseme Limitations**: Without CUDA GPU **Wav2Lip** weights (`WAV2LIP_CHECKPOINT_PATH`), mouth movement uses CPU geometric warping + subtle crevice shading (`AudioVisemeLipSyncAdapter`). Subtle articulation works well on frontal/near-frontal faces, while extreme side profiles, rapid occlusion by hands, or dark facial hair remain physically harder than neural GPU lip synthesis.
- **Background Separation**: Uses FFmpeg frequency band rejection (`bandreject=f=1200:w=1800`) rather than neural source separation (e.g. Demucs), so loud music overlapping speech frequencies may retain light vocal bleed.

---

## 5. Model Licensing, Hardware Requirements, & Costs

| Component | License | Hardware Needed | Expected Cost | Limitations |
| :--- | :--- | :--- | :--- | :--- |
| **Faster-Whisper (`base-int8`)** | MIT License | CPU (4+ cores, 2 GB RAM) | Free (Local) | Indic languages rely on Google Speech Recognition primary path due to Whisper `base` script hallucinations. |
| **OpenCV YuNet** | Apache 2.0 / MIT | CPU | Free (Local) | Extreme profiles/hands can temporarily drop detection confidence (gating skips warping during loss). |
| **Deep-Translator / MyMemory** | MIT Wrapper | Internet Access | Free (Prototype) | Rate limits possible on heavy usage; offline phrase dictionary handles basic offline cases only. |
| **Edge-TTS** | MIT Wrapper | Internet Access | Free (No API Key) | Pre-trained voices only; does **not** clone speaker identity. |
| **Coqui XTTS-v2 (Optional)** | Coqui Public Model License (CPML) | 8 GB+ VRAM GPU recommended | Free (Non-commercial CPML) | Requires `torch` + `TTS` (~3 GB download); no `te`/`ta`/`kn`/`vi` support. |
| **ElevenLabs API (Optional)** | Proprietary SaaS | Internet + API Key | Paid API ($5+/mo) | Requires `ELEVENLABS_API_KEY`; `eleven_multilingual_v2` does not support `te`/`ta`. |
| **Wav2Lip (Optional)** | Non-commercial Research | CUDA GPU (4 GB+ VRAM) | Free (Research only) | Requires separate checkpoint & inference repo; defaults to CPU `AudioVisemeLipSyncAdapter`. |

---

## 6. Setup & Running the Prototype

### Prerequisites
- **Python 3.10+** (Tested on Python 3.11)
- **FFmpeg** installed and available on `PATH` (Tested on FFmpeg 9.0.2)

### Installation & Launch
```powershell
pip install -r requirements.txt

# Optional: enable ElevenLabs Instant Voice Cloning
$env:ELEVENLABS_API_KEY="your_key_here"

# Optional: enable OpenAI translation
$env:OPENAI_API_KEY="your_key_here"

python run.py
```
Open **http://127.0.0.1:8000** in your browser.

---

## 7. Consent, Privacy, & Sample Workflow

- **Explicit Permission Gate**: Audio synthesis requires checking the speaker consent box before proceeding. Uploaded clips live in local job folders (`storage/jobs/<job_id>/`), are not exposed publicly, and can be deleted immediately via **Delete Job Data** (`DELETE /api/jobs/{job_id}`).
- **Bundled Test Clips (`samples/`)**: Includes synthetic `sample_en_speaker.mp4`, `sample_es_speaker.mp4`, `sample_noface.mp4`, and `sample_multiface.mp4` generated with [generate_samples.py](samples/generate_samples.py) (no copyrighted footage).
