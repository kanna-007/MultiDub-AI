import json
import uuid
import asyncio
import logging
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Any
from datetime import datetime

from backend.config import JOBS_DIR, DEFAULT_BACKGROUND_VOLUME, DEFAULT_DIALOGUE_VOLUME
from backend.models.schemas import (
    JobStatusResponse, FaceCheckResult, TranscriptPayload,
    TranslationItem, AudioTrackInfo, VideoDubResult, TranscriptSegment
)
from backend.core.languages import (
    get_language, get_language_registry, get_runtime_voice_cloning_status
)
from backend.modules.audio.extractor import prepare_media_segments
from backend.modules.audio.separator import extract_ambient_background
from backend.modules.audio.mixer import mix_dubbed_audio
from backend.modules.face.verifier import FaceVerifier
from backend.modules.asr.whisper_adapter import FasterWhisperAdapter
from backend.modules.asr.heuristic_asr import HeuristicOfflineASRAdapter
from backend.modules.translation.deep_translator_adapter import DeepTranslatorAdapter
from backend.modules.voice.base import VoicePreservationUnavailableError
from backend.modules.voice.xtts_adapter import XTTSVoiceCloningAdapter
from backend.modules.voice.reference import select_best_voice_reference, detect_active_speech_span
from backend.modules.lipsync.wav2lip_adapter import Wav2LipAdapter

logger = logging.getLogger(__name__)


def _build_atempo_chain(tempo: float) -> str:
    """Builds a valid chained FFmpeg atempo filter expression for any ratio >= 0.5."""
    factors = []
    remaining = float(tempo)
    while remaining > 2.0:
        factors.append("atempo=2.0")
        remaining /= 2.0
    while remaining < 0.5:
        factors.append("atempo=0.5")
        remaining /= 0.5
    factors.append(f"atempo={remaining:.4f}")
    return ",".join(factors)


def _probe_duration(media_path: Path, fallback: float = 0.0) -> float:
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(media_path)],
            capture_output=True, text=True, check=True
        )
        return float(out.stdout.strip())
    except Exception:
        return fallback


class JobManager:
    def __init__(self):
        self.jobs: Dict[str, Dict[str, Any]] = {}
        self._job_locks: Dict[str, asyncio.Lock] = {}
        self.face_verifier = FaceVerifier()

        try:
            self.asr_adapter = FasterWhisperAdapter(model_size="base")
        except Exception:
            self.asr_adapter = HeuristicOfflineASRAdapter()

        self.translation_adapter = DeepTranslatorAdapter()
        self.voice_adapter = XTTSVoiceCloningAdapter()
        self.lipsync_adapter = Wav2LipAdapter()

    def create_job(self, original_filename: str) -> str:
        job_id = str(uuid.uuid4())[:8]
        job_dir = JOBS_DIR / job_id
        job_dir.mkdir(parents=True, exist_ok=True)

        job_data = {
            "job_id": job_id,
            "job_dir": str(job_dir),
            "created_at": datetime.now().isoformat(),
            "original_filename": original_filename,
            "original_video_path": str(job_dir / "original.mp4"),
            "video_path": str(job_dir / "clip_30s.mp4"),
            "audio_path": str(job_dir / "extracted_speech.wav"),
            "full_audio_path": str(job_dir / "full_speech.wav"),
            "voice_ref_path": str(job_dir / "voice_reference.wav"),
            "ambient_path": str(job_dir / "ambient_background.wav"),

            # Step & Status Tracking
            "current_step": 1,
            "step_name": "Video Uploaded",
            "progress_percent": 10,
            "status": "ready_for_user",
            "error": None,
            "duration": 0.0,
            "source_duration": 0.0,
            "was_trimmed_to_30s": False,
            "duration_notice": None,

            # Stage Data
            "face_check": None,
            "voice_reference": None,
            "detected_language": None,
            "detected_language_confidence": None,
            "source_language": None,
            "transcript": None,
            "selected_targets": [],
            "translations": {},
            "consent_confirmed": False,
            "allow_synthetic_fallback": False,
            "voice_cloning_availability": {},
            "generated_audio": {},
            "final_videos": {},
            "logs": [f"[{datetime.now().strftime('%H:%M:%S')}] Job created for '{original_filename}'"]
        }
        self.jobs[job_id] = job_data
        self._save_state(job_id)
        return job_id

    def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        if job_id not in self.jobs:
            state_file = JOBS_DIR / job_id / "state.json"
            if state_file.exists():
                with open(state_file, "r", encoding="utf-8") as f:
                    self.jobs[job_id] = json.load(f)
        return self.jobs.get(job_id)

    def _save_state(self, job_id: str):
        job = self.jobs.get(job_id)
        if not job:
            return
        state_file = Path(job["job_dir"]) / "state.json"
        try:
            with open(state_file, "w", encoding="utf-8") as f:
                json.dump(job, f, indent=2)
        except Exception as e:
            logger.error(f"Failed to persist job state: {e}")

    def add_log(self, job_id: str, message: str):
        job = self.get_job(job_id)
        if job:
            log_entry = f"[{datetime.now().strftime('%H:%M:%S')}] {message}"
            job["logs"].append(log_entry)
            logger.info(f"Job {job_id}: {message}")
            self._save_state(job_id)

    async def process_step2_audio_and_face(self, job_id: str) -> bool:
        """
        Step 2: Accept full video (even >30s), time-lock first <=30s CFR segment + audio,
                isolate ambient bed, and select cleanest voice reference (may use >30s audio).
        Step 3: Verify single visible speaker face on the processed clip & detect language.
        """
        job = self.get_job(job_id)
        if not job:
            return False

        job["status"] = "processing"
        job["current_step"] = 2
        job["step_name"] = "Analyzing Video, Trimming First 30s & Extracting Audio"
        job["progress_percent"] = 18
        job["error"] = None
        self.add_log(job_id, "Analyzing uploaded video streams and preparing aligned media segment...")

        orig_video_path = Path(job.get("original_video_path") or job["video_path"])
        clip_video_path = Path(job["video_path"])
        audio_path = Path(job["audio_path"])
        full_audio_path = Path(job["full_audio_path"])
        voice_ref_path = Path(job["voice_ref_path"])
        ambient_path = Path(job["ambient_path"])

        prep = prepare_media_segments(
            original_video_path=orig_video_path,
            processed_video_path=clip_video_path,
            speech_30s_wav=audio_path,
            full_speech_wav=full_audio_path,
        )
        if not prep.get("success"):
            msg = prep.get("message", "Media preparation failed.")
            job["status"] = "failed"
            job["error"] = msg
            self.add_log(job_id, f"Media analysis failed: {msg}")
            self._save_state(job_id)
            return False

        job["source_duration"] = prep["source_duration"]
        job["duration"] = prep["processed_duration"]
        job["was_trimmed_to_30s"] = prep["was_trimmed_to_30s"]
        job["duration_notice"] = prep["duration_notice"]

        if prep["duration_notice"]:
            self.add_log(job_id, prep["duration_notice"])
        else:
            self.add_log(job_id, f"Prepared aligned {prep['processed_duration']:.1f}s segment ({prep['fps']} fps).")

        # Extract background ambiance from the processed 30s clip
        extract_ambient_background(audio_path, ambient_path)

        # Select the clearest speaker voice reference across full source audio (including >30s)
        ref_candidate = full_audio_path if prep.get("has_full_audio") else audio_path
        try:
            ref_info = select_best_voice_reference(ref_candidate, voice_ref_path)
            job["voice_reference"] = ref_info.dict()
            self.add_log(job_id, ref_info.notes)
        except Exception as e:
            logger.warning(f"Voice reference extraction failed ({e}); using 30s clip audio.")

        # 2. Verify Face & Estimate Active Speaker Track on the processed segment
        job["current_step"] = 3
        job["step_name"] = "Verifying Speaker Face & Activity"
        job["progress_percent"] = 28
        self.add_log(job_id, "Tracking face regions, filtering static background objects, and analyzing audio voices...")

        preview_img_path = Path(job["job_dir"]) / "face_preview.jpg"
        face_result = self.face_verifier.verify_video(
            clip_video_path,
            audio_path=audio_path,
            preview_out_path=preview_img_path,
        )
        if preview_img_path.exists():
            face_result.preview_image_url = f"/api/jobs/{job_id}/face-preview"
        job["face_check"] = face_result.dict()

        if not face_result.is_valid:
            if face_result.selection_required:
                # Non-fatal interactive state: ask user to choose the speaking person
                job["status"] = "ready_for_user"
                job["step_name"] = "Select the Person Speaking"
                job["progress_percent"] = 32
                job["error"] = None
                self.add_log(job_id, f"Speaker selection needed: {face_result.message}")
                self._save_state(job_id)
                return True

            job["status"] = "failed"
            job["error"] = f"Face Verification Error: {face_result.message}"
            self.add_log(job_id, f"Verification rejected: {face_result.message}")
            self._save_state(job_id)
            return False

        self.add_log(job_id, f"Face & speaker verified: {face_result.message}")
        return await self._run_language_detection(job_id)

    async def _run_language_detection(self, job_id: str) -> bool:
        """Runs ASR language detection on the processed audio track."""
        job = self.get_job(job_id)
        if not job:
            return False

        audio_path = Path(job["audio_path"])
        job["step_name"] = "Detecting Spoken Language"
        job["progress_percent"] = 35
        detected_lang, prob = self.asr_adapter.detect_language(audio_path)
        job["detected_language"] = detected_lang
        job["source_language"] = detected_lang
        job["detected_language_confidence"] = round(prob, 2)
        confidence_note = ""
        if prob < 0.70:
            confidence_note = (
                f" LOW CONFIDENCE ({prob:.0%}): The detected language may be wrong. "
                "Please manually select the correct source language before transcribing."
            )
        self.add_log(job_id, f"Detected source language: '{detected_lang}' (confidence: {prob:.0%}){confidence_note}")

        job["status"] = "ready_for_user"
        job["progress_percent"] = 38
        self._save_state(job_id)
        return True

    async def select_speaker_track(self, job_id: str, track_id: int) -> bool:
        """
        Locks the selected person's face track (`sample_bbox` & `selected_track_id`)
        across the entire 30-second pipeline and proceeds to language detection.
        """
        job = self.get_job(job_id)
        if not job or not job.get("face_check"):
            return False

        fc = job["face_check"]
        candidates = fc.get("face_candidates") or []
        chosen = next((c for c in candidates if int(c["track_id"]) == int(track_id)), None)
        if not chosen:
            return False

        fc["selected_track_id"] = int(track_id)
        fc["sample_bbox"] = chosen["bbox"]
        fc["is_valid"] = True
        fc["selection_required"] = False
        fc["verification_status"] = "user_selected_speaker"
        fc["error_code"] = None
        for c in candidates:
            c["classification"] = "active_speaker" if int(c["track_id"]) == int(track_id) else "person_silent"
        fc["message"] = f"Selected {chosen.get('label', f'Person {track_id}')} for face-locked dubbing and lip-sync."

        job["error"] = None
        self.add_log(job_id, f"User selected speaker track #{track_id} ({chosen.get('label')}) bbox={chosen['bbox']}.")

        if not job.get("detected_language"):
            return await self._run_language_detection(job_id)

        job["status"] = "ready_for_user"
        self._save_state(job_id)
        return True

    async def process_step4_transcribe(self, job_id: str, custom_source_lang: Optional[str] = None) -> bool:
        """Step 4: Transcribe speech in detected/selected source language."""
        job = self.get_job(job_id)
        if not job:
            return False

        if custom_source_lang:
            job["source_language"] = custom_source_lang
            self.add_log(job_id, f"Source language set to '{custom_source_lang}' by user.")

        lang_to_use = job.get("source_language") or job.get("detected_language") or "en"
        job["status"] = "processing"
        job["current_step"] = 4
        job["step_name"] = "Transcribing Speech"
        job["progress_percent"] = 42
        job["error"] = None
        self.add_log(job_id, f"Transcribing first {job.get('duration', 30)}s using {self.asr_adapter.get_name()} in [{lang_to_use}]...")

        try:
            transcript_res = self.asr_adapter.transcribe(Path(job["audio_path"]), language=lang_to_use)
            job["transcript"] = transcript_res.dict()
            job["status"] = "ready_for_user"
            job["progress_percent"] = 48
            self.add_log(job_id, f"Transcription completed ({len(transcript_res.segments)} segments). Ready for user review.")
            self._save_state(job_id)
            return True
        except Exception as e:
            logger.error(f"Transcription failed: {e}")
            job["status"] = "failed"
            job["error"] = f"Transcription error: {str(e)}"
            self.add_log(job_id, f"Transcription failed: {str(e)}")
            self._save_state(job_id)
            return False

    def update_transcript(self, job_id: str, updated_text: str) -> bool:
        job = self.get_job(job_id)
        if not job or not job.get("transcript"):
            return False
        job["transcript"]["text"] = updated_text.strip()
        self.add_log(job_id, "User updated source transcript text.")
        self._save_state(job_id)
        return True

    async def process_step6_translate(self, job_id: str, target_languages: List[str]) -> bool:
        """Step 5 & 6: Validate chosen targets, check voice-cloning readiness, and translate."""
        job = self.get_job(job_id)
        if not job or not job.get("transcript"):
            return False

        registry = get_language_registry()
        valid_targets = [tgt for tgt in target_languages if tgt in registry]
        if not valid_targets:
            job["status"] = "failed"
            job["error"] = "No valid supported target languages selected."
            self._save_state(job_id)
            return False

        job["selected_targets"] = valid_targets
        job["generated_audio"] = {}
        job["final_videos"] = {}
        job["error"] = None
        job["status"] = "processing"
        job["current_step"] = 6
        job["step_name"] = "Translating Transcript"
        job["progress_percent"] = 55

        src_text = job["transcript"]["text"]
        src_lang = job.get("source_language", "en")

        # Record exact runtime cloning status per selected target language
        job["voice_cloning_availability"] = {
            tgt: get_runtime_voice_cloning_status(tgt) for tgt in valid_targets
        }

        self.add_log(job_id, f"Translating into {len(valid_targets)} languages: {', '.join(valid_targets)}")

        translations = {}
        for tgt in valid_targets:
            lang_cap = registry[tgt]
            self.add_log(job_id, f"Translating from [{src_lang}] to [{tgt} - {lang_cap.name}]...")
            translated_text = self.translation_adapter.translate(src_text, src_lang, tgt)
            translations[tgt] = {
                "target_lang": tgt,
                "text": translated_text,
                "segments": []
            }

        job["translations"] = translations
        job["status"] = "ready_for_user"
        job["progress_percent"] = 65
        self.add_log(job_id, "Translations ready for user review and editing.")
        self._save_state(job_id)
        return True

    def update_translation(self, job_id: str, target_lang: str, updated_text: str) -> bool:
        job = self.get_job(job_id)
        if not job or target_lang not in job.get("translations", {}):
            return False
        job["translations"][target_lang]["text"] = updated_text.strip()
        self.add_log(job_id, f"User updated translation for [{target_lang}].")
        self._save_state(job_id)
        return True

    async def process_step7_generate_speech(
        self,
        job_id: str,
        consent_granted: bool,
        allow_synthetic_fallback: bool = False,
    ) -> bool:
        """
        Step 7: Synthesize dubbed speech for each selected target language.
        Uses clean voice reference (from >30s if available), enforces explicit consent
        and non-silent voice preservation checks, and time-aligns speech to clip timestamps.
        """
        job = self.get_job(job_id)
        if not job or not job.get("translations"):
            return False

        job["consent_confirmed"] = consent_granted
        job["allow_synthetic_fallback"] = allow_synthetic_fallback
        job["generated_audio"] = {}
        job["final_videos"] = {}
        job["error"] = None
        job["status"] = "processing"
        job["current_step"] = 7
        job["step_name"] = "Generating Dubbed Speech"
        job["progress_percent"] = 72
        self.add_log(
            job_id,
            f"Synthesizing dubbed speech (consent={consent_granted}, allow_synthetic_fallback={allow_synthetic_fallback})..."
        )

        job_dir = Path(job["job_dir"])
        voice_ref_file = Path(job.get("voice_ref_path") or job["audio_path"])
        if not voice_ref_file.exists():
            voice_ref_file = Path(job["audio_path"])

        ref_meta = job.get("voice_reference") or {}
        voice_register = ref_meta.get("voice_register", "unknown")
        est_pitch_hz = ref_meta.get("estimated_pitch_hz")

        # Refresh availability map
        job["voice_cloning_availability"] = {
            tgt: get_runtime_voice_cloning_status(tgt) for tgt in job["translations"].keys()
        }

        # Measure original active speech onset in the processed 30s audio
        orig_speech_start, orig_speech_end = detect_active_speech_span(Path(job["audio_path"]))
        video_dur = float(job.get("duration") or 0.0)

        generated_audio = {}
        try:
            for tgt, trans_item in job["translations"].items():
                tgt_text = trans_item["text"]
                raw_audio_path = job_dir / f"speech_{tgt}.wav"
                mixed_audio_path = job_dir / f"mixed_{tgt}.wav"

                self.add_log(job_id, f"Synthesizing speech for [{tgt}]...")
                track_info = await self.voice_adapter.synthesize(
                    text=tgt_text,
                    target_lang=tgt,
                    reference_audio_path=voice_ref_file,
                    output_wav_path=raw_audio_path,
                    consent_granted=consent_granted,
                    prefer_cloning=True,
                    allow_synthetic_fallback=allow_synthetic_fallback,
                    voice_register=voice_register,
                    estimated_pitch_hz=est_pitch_hz,
                )

                # Time-align speech cleanly to original speaker's speech onset & processed duration
                if video_dur > 0.5:
                    # Leave 0.1s safety margin before end of clip; cap delay sensibly
                    lead_in = orig_speech_start if orig_speech_start < max(0.0, video_dur - 2.0) else 0.0
                    target_end = min(video_dur * 0.97, orig_speech_end) if orig_speech_end > lead_in + 1.5 else video_dur * 0.97
                    max_speech_window = max(1.0, (video_dur - lead_in) * 0.97)
                    desired_window = max(1.0, min(max_speech_window, target_end - lead_in))

                    actual_dur = _probe_duration(raw_audio_path, track_info.duration)
                    filters = []
                    # Compress speech tempo if longer than available window (or stretch lightly if too fast vs speaker span)
                    if actual_dur > max_speech_window:
                        tempo = actual_dur / desired_window
                        filters.append(_build_atempo_chain(tempo))
                        self.add_log(
                            job_id,
                            f"[{tgt}] Time-aligned speech from {actual_dur:.2f}s to {actual_dur / tempo:.2f}s "
                            f"(tempo={tempo:.2f}x) to match speaker window [{lead_in:.1f}s–{video_dur:.1f}s]."
                        )

                    delay_ms = int(round(lead_in * 1000))
                    if delay_ms >= 80:
                        filters.append(f"adelay={delay_ms}:all=1")

                    if filters:
                        aligned_wav = raw_audio_path.with_name(f"speech_{tgt}_aligned.wav")
                        try:
                            subprocess.run(
                                [
                                    "ffmpeg", "-y", "-loglevel", "error",
                                    "-i", str(raw_audio_path),
                                    "-af", ",".join(filters),
                                    "-acodec", "pcm_s16le", "-ar", "44100", "-ac", "1",
                                    str(aligned_wav)
                                ],
                                capture_output=True, check=True
                            )
                            if aligned_wav.exists() and aligned_wav.stat().st_size > 0:
                                aligned_wav.replace(raw_audio_path)
                        except Exception as align_err:
                            logger.warning(f"Audio timeline alignment failed for [{tgt}]: {align_err}")
                            if aligned_wav.exists():
                                aligned_wav.unlink(missing_ok=True)

                    track_info.duration = round(_probe_duration(raw_audio_path, track_info.duration), 2)

                # Mix speech with ambient background locked to exact processed video duration
                mix_dubbed_audio(
                    speech_wav=raw_audio_path,
                    ambient_wav=Path(job["ambient_path"]),
                    output_mixed_wav=mixed_audio_path,
                    speech_weight=DEFAULT_DIALOGUE_VOLUME,
                    ambient_weight=DEFAULT_BACKGROUND_VOLUME,
                    target_duration=video_dur if video_dur > 0.5 else None,
                )

                track_info.audio_url = f"/api/jobs/{job_id}/audio/{tgt}"
                generated_audio[tgt] = track_info.dict()
                self.add_log(job_id, f"[{tgt}] audio ready: {track_info.notice}")

        except VoicePreservationUnavailableError as vpe:
            msg = str(vpe)
            job["status"] = "ready_for_user"
            job["current_step"] = 7
            job["step_name"] = "Voice Preservation Unavailable — Choice Required"
            job["progress_percent"] = 68
            job["error"] = msg
            self.add_log(job_id, f"Blocked generic voice substitution: {msg}")
            self._save_state(job_id)
            return False

        job["generated_audio"] = generated_audio
        job["current_step"] = 8
        job["step_name"] = "Audio Preview Ready"
        job["status"] = "ready_for_user"
        job["progress_percent"] = 82
        self.add_log(job_id, "Generated audio tracks ready for user preview before applying lip-sync.")
        self._save_state(job_id)
        return True

    async def process_step9_lipsync_and_export(self, job_id: str) -> bool:
        """Step 9 & 10: Generate lip-synced video locked to exact final target-language audio."""
        lock = self._job_locks.setdefault(job_id, asyncio.Lock())
        if lock.locked():
            logger.info(f"Job {job_id}: Lip-sync already running; skipping duplicate request.")
            return False

        async with lock:
            job = self.get_job(job_id)
            if not job or not job.get("generated_audio"):
                return False

            job["status"] = "processing"
            job["current_step"] = 9
            job["step_name"] = "Synthesizing Lip-Sync & Muxing Final Videos"
            job["progress_percent"] = 85
            job["final_videos"] = {}
            job["error"] = None
            self._save_state(job_id)

            video_path = Path(job["video_path"])
            job_dir = Path(job["job_dir"])
            face_check_data = FaceCheckResult(**job["face_check"])

            final_videos = {}
            for tgt, audio_info in job["generated_audio"].items():
                raw_speech_path = job_dir / f"speech_{tgt}.wav"
                mixed_audio_path = job_dir / f"mixed_{tgt}.wav"
                output_video_path = job_dir / f"dubbed_{tgt}.mp4"
                temp_video_path = job_dir / f"dubbed_{tgt}.tmp.mp4"

                self.add_log(job_id, f"Generating time-locked lip-synced video for [{tgt}]...")
                success, message = self.lipsync_adapter.sync(
                    video_path=video_path,
                    audio_path=mixed_audio_path,
                    output_video_path=temp_video_path,
                    face_check=face_check_data,
                    speech_audio_path=raw_speech_path if raw_speech_path.exists() else None,
                )

                if not success or not temp_video_path.exists() or temp_video_path.stat().st_size == 0:
                    if temp_video_path.exists():
                        temp_video_path.unlink(missing_ok=True)
                    logger.error(f"Lip-sync failed for [{tgt}]: {message}")
                    self.add_log(job_id, f"Lip-sync error for [{tgt}]: {message}")
                    continue

                temp_video_path.replace(output_video_path)
                out_dur = round(_probe_duration(output_video_path, float(job.get("duration") or 0.0)), 2)
                final_videos[tgt] = {
                    "target_lang": tgt,
                    "video_url": f"/api/jobs/{job_id}/video/{tgt}",
                    "audio_url": f"/api/jobs/{job_id}/audio/{tgt}",
                    "duration": out_dur,
                    "voice_type": audio_info["voice_type"],
                    "voice_preserved": bool(audio_info.get("voice_preserved", False)),
                    "lip_sync_engine": message,
                    "message": f"Successfully dubbed into {get_language(tgt).name if get_language(tgt) else tgt}.",
                    "ready": True,
                }
                self.add_log(job_id, f"Final dubbed video generated for [{tgt}] ({out_dur:.2f}s)!")

            job["final_videos"] = final_videos
            job["current_step"] = 10
            job["step_name"] = "Completed"
            job["progress_percent"] = 100
            job["status"] = "completed"
            self.add_log(job_id, "Dubbing pipeline completed successfully! Videos ready for preview and comparison.")
            self._save_state(job_id)
            return True

    def list_jobs(self) -> Dict[str, Any]:
        """Returns persisted jobs sorted newest-first plus real aggregate statistics."""
        items: List[Dict[str, Any]] = []
        if JOBS_DIR.exists():
            for state_file in JOBS_DIR.glob("*/state.json"):
                try:
                    with open(state_file, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    jid = data.get("job_id")
                    if not jid:
                        continue
                    has_video = (
                        Path(data.get("video_path", "")).exists()
                        or Path(data.get("original_video_path", "")).exists()
                    )
                    final_vids = data.get("final_videos") or {}
                    items.append({
                        "job_id": jid,
                        "original_filename": data.get("original_filename", "Untitled Video"),
                        "created_at": data.get("created_at", ""),
                        "status": data.get("status", "ready_for_user"),
                        "current_step": data.get("current_step", 1),
                        "total_steps": 10,
                        "step_name": data.get("step_name", ""),
                        "progress_percent": data.get("progress_percent", 0),
                        "duration": data.get("duration") or 0.0,
                        "source_duration": data.get("source_duration") or data.get("duration") or 0.0,
                        "was_trimmed_to_30s": bool(data.get("was_trimmed_to_30s", False)),
                        "source_language": data.get("source_language") or data.get("detected_language"),
                        "detected_language": data.get("detected_language"),
                        "selected_targets": data.get("selected_targets", []),
                        "exported_languages": list(final_vids.keys()),
                        "final_videos": final_vids,
                        "error": data.get("error"),
                        "thumbnail_url": f"/api/jobs/{jid}/thumbnail" if has_video else None,
                    })
                except Exception as e:
                    logger.warning(f"Skipping unreadable state {state_file}: {e}")

        items.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        total_exported = sum(len(x.get("exported_languages") or []) for x in items)
        total_seconds = sum(float(x.get("duration") or 0.0) for x in items)
        stats = {
            "total_projects": len(items),
            "completed_projects": sum(1 for x in items if x["status"] == "completed"),
            "processing_projects": sum(1 for x in items if x["status"] in ("processing", "ready_for_user")),
            "failed_projects": sum(1 for x in items if x["status"] == "failed"),
            "total_exported_videos": total_exported,
            "total_processed_minutes": round(total_seconds / 60.0, 1),
        }
        return {"jobs": items, "stats": stats}

    def discard_job(self, job_id: str) -> bool:
        """Permanently purges job files from storage for privacy compliance."""
        job = self.get_job(job_id)
        if not job:
            return False
        job_dir = Path(job["job_dir"])
        if job_dir.exists():
            import shutil
            shutil.rmtree(job_dir, ignore_errors=True)
        if job_id in self.jobs:
            del self.jobs[job_id]
        return True
