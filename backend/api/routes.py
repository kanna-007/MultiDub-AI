import re
import shutil
import logging
from pathlib import Path
from typing import List, Optional
import cv2
from fastapi import APIRouter, UploadFile, File, Form, Header, HTTPException, BackgroundTasks, status
from fastapi.responses import FileResponse, JSONResponse

from backend.config import (
    MAX_FILE_SIZE_BYTES, ALLOWED_EXTENSIONS, SAMPLES_DIR, PRIVACY_STATEMENT
)
from backend.models.schemas import (
    JobStatusResponse, TranscriptPayload, TranslationUpdateRequest,
    TargetSelectionRequest, VoiceConsentRequest, SpeakerSelectionRequest,
    AuthRegisterRequest, AuthLoginRequest
)
from backend.core.job_manager import JobManager
from backend.core.auth import AuthStore
from backend.core.languages import get_language_registry, get_supported_target_languages

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api")
job_manager = JobManager()
auth_store = AuthStore()

@router.get("/languages")
async def get_languages():
    """Returns the comprehensive language capability registry."""
    return {
        "languages": list(get_language_registry().values()),
        "total": len(get_language_registry()),
        "privacy_statement": PRIVACY_STATEMENT
    }


def _extract_bearer_token(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return authorization.strip()


@router.post("/auth/register")
async def auth_register(payload: AuthRegisterRequest):
    """Creates a local MultiDub AI workspace account and returns a session token."""
    ok, msg, res = auth_store.register(payload.name, payload.email, payload.password)
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)
    return {"message": msg, "token": res["token"], "user": res["user"]}


@router.post("/auth/login")
async def auth_login(payload: AuthLoginRequest):
    """Authenticates an existing local workspace user and returns a session token."""
    ok, msg, res = auth_store.login(payload.email, payload.password)
    if not ok:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=msg)
    return {"message": msg, "token": res["token"], "user": res["user"]}


@router.get("/auth/me")
async def auth_me(authorization: Optional[str] = Header(None)):
    """Returns the authenticated workspace user if signed in."""
    user = auth_store.get_user_by_token(_extract_bearer_token(authorization))
    if not user:
        return {"authenticated": False, "user": None}
    return {"authenticated": True, "user": user}


@router.post("/auth/logout")
async def auth_logout(authorization: Optional[str] = Header(None)):
    """Invalidates the current workspace session token."""
    auth_store.logout(_extract_bearer_token(authorization))
    return {"message": "Signed out successfully."}


@router.get("/jobs")
async def list_jobs():
    """Returns persisted dubbing projects and dashboard summary statistics."""
    return job_manager.list_jobs()

@router.get("/samples")
async def list_sample_videos():
    """Lists preloaded test clips available for one-click testing."""
    samples = [
        {
            "id": "sample_en_speaker.mp4",
            "name": "English Speaker Demo",
            "language": "English (en)",
            "description": "Short 10-second clip of a single speaker explaining multilingual dubbing.",
            "expected_outcome": "Passes face check, transcribes English, allows dubbing into any target."
        },
        {
            "id": "sample_es_speaker.mp4",
            "name": "Spanish Speaker Demo",
            "language": "Spanish (es)",
            "description": "Short 8-second clip of a single speaker presenting in Spanish.",
            "expected_outcome": "Demonstrates automatic detection of non-English source language."
        },
        {
            "id": "sample_noface.mp4",
            "name": "Negative Test: Landscape / No Face",
            "language": "Instrumental (no voice)",
            "description": "Scenery clip without any human speaker.",
            "expected_outcome": "Triggers NO_FACE_DETECTED diagnostic error and halts pipeline."
        },
        {
            "id": "sample_multiface.mp4",
            "name": "Multi-Person Test: Interactive Speaker Selection",
            "language": "Silent / Multi-Person",
            "description": "Clip with two visible people in frame so speaker selection can be tested.",
            "expected_outcome": "Prompts user to select which visible person track to dub instead of failing."
        }
    ]
    return {"samples": samples}

@router.post("/upload")
async def upload_video(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...)
):
    """
    Step 1: Upload a short video file.
    Validates file format, size limits, and initiates extraction and face verification.
    """
    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported format '{ext}'. Allowed: {', '.join(ALLOWED_EXTENSIONS)}"
        )

    # Read and check file size (explicitly separate from 30-second processing window)
    contents = await file.read()
    if len(contents) > MAX_FILE_SIZE_BYTES:
        max_mb = MAX_FILE_SIZE_BYTES // (1024 * 1024)
        actual_mb = round(len(contents) / (1024 * 1024), 1)
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=(
                f"Upload file size ({actual_mb} MB) exceeds the {max_mb} MB upload size limit. "
                "(Note: file size is checked separately from duration — videos longer than 30 seconds "
                "are accepted automatically as long as the file size is under this limit.)"
            )
        )

    job_id = job_manager.create_job(file.filename)
    job = job_manager.get_job(job_id)
    video_dest = Path(job["original_video_path"])

    with open(video_dest, "wb") as f:
        f.write(contents)

    # Launch Steps 2 & 3 in background
    background_tasks.add_task(job_manager.process_step2_audio_and_face, job_id)

    return {
        "job_id": job_id,
        "message": "Video uploaded successfully. Initiating audio extraction and face verification.",
        "status": "processing"
    }

@router.post("/load-sample")
async def load_sample(
    background_tasks: BackgroundTasks,
    sample_id: str = Form(...)
):
    """Loads a bundled sample video for testing."""
    sample_path = SAMPLES_DIR / sample_id
    if not sample_path.exists():
        raise HTTPException(status_code=404, detail=f"Sample '{sample_id}' not found.")

    job_id = job_manager.create_job(sample_id)
    job = job_manager.get_job(job_id)
    video_dest = Path(job["original_video_path"])

    shutil.copy(sample_path, video_dest)

    # Trigger audio extraction and face check
    background_tasks.add_task(job_manager.process_step2_audio_and_face, job_id)

    return {
        "job_id": job_id,
        "message": f"Sample '{sample_id}' loaded. Running verification...",
        "status": "processing"
    }

@router.get("/jobs/{job_id}")
async def get_job_status(job_id: str):
    """Retrieves full job status and progress details across steps 1-10."""
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")

    return JobStatusResponse(
        job_id=job["job_id"],
        current_step=job["current_step"],
        total_steps=10,
        step_name=job["step_name"],
        progress_percent=job["progress_percent"],
        status=job["status"],
        error=job.get("error"),
        video_filename=job.get("original_filename"),
        video_url=f"/api/jobs/{job_id}/original-video",
        full_video_url=f"/api/jobs/{job_id}/full-video",
        duration=job.get("duration"),
        source_duration=job.get("source_duration"),
        was_trimmed_to_30s=bool(job.get("was_trimmed_to_30s", False)),
        duration_notice=job.get("duration_notice"),
        face_check=job.get("face_check"),
        voice_reference=job.get("voice_reference"),
        detected_language=job.get("detected_language"),
        detected_language_confidence=job.get("detected_language_confidence"),
        source_language=job.get("source_language"),
        transcript=job.get("transcript"),
        selected_targets=job.get("selected_targets", []),
        translations=job.get("translations", {}),
        consent_confirmed=job.get("consent_confirmed", False),
        allow_synthetic_fallback=bool(job.get("allow_synthetic_fallback", False)),
        voice_cloning_availability=job.get("voice_cloning_availability", {}),
        generated_audio=job.get("generated_audio", {}),
        final_videos=job.get("final_videos", {}),
        logs=job.get("logs", [])
    )

@router.post("/jobs/{job_id}/select-speaker")
async def select_speaker(job_id: str, payload: SpeakerSelectionRequest):
    """Step 3: Lets the user pick which detected person track is speaking."""
    success = await job_manager.select_speaker_track(job_id, payload.track_id)
    if not success:
        raise HTTPException(status_code=400, detail="Invalid job or speaker track ID.")
    return {"message": f"Selected speaker track {payload.track_id}.", "status": "ready_for_user"}

@router.get("/jobs/{job_id}/face-preview")
async def get_face_preview(job_id: str):
    """Serves the preview frame used to draw clickable face selection markers."""
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    preview_path = Path(job["job_dir"]) / "face_preview.jpg"
    if not preview_path.exists():
        raise HTTPException(status_code=404, detail="Face preview image not found.")
    return FileResponse(str(preview_path), media_type="image/jpeg")

@router.post("/jobs/{job_id}/transcribe")
async def transcribe_job(
    job_id: str,
    background_tasks: BackgroundTasks,
    source_language: Optional[str] = Form(None)
):
    """Step 4: Transcribes source speech in the chosen/detected language."""
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")

    background_tasks.add_task(job_manager.process_step4_transcribe, job_id, source_language)
    return {"message": "Transcription scheduled.", "status": "processing"}

@router.put("/jobs/{job_id}/transcript")
async def update_transcript(job_id: str, payload: TranscriptPayload):
    """Step 4 (Edit): Lets user edit the source transcript text before translation."""
    success = job_manager.update_transcript(job_id, payload.text)
    if not success:
        raise HTTPException(status_code=400, detail="Unable to update transcript.")
    return {"message": "Transcript updated successfully."}

@router.post("/jobs/{job_id}/translate")
async def translate_job(
    job_id: str,
    payload: TargetSelectionRequest,
    background_tasks: BackgroundTasks
):
    """Steps 5 & 6: Translates transcript into each selected target language."""
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")

    background_tasks.add_task(job_manager.process_step6_translate, job_id, payload.target_languages)
    return {"message": "Translations scheduled.", "status": "processing"}

@router.put("/jobs/{job_id}/translations")
async def update_translation(job_id: str, payload: TranslationUpdateRequest):
    """Step 6 (Edit): Lets user edit translations for any target language."""
    success = job_manager.update_translation(job_id, payload.target_lang, payload.text)
    if not success:
        raise HTTPException(status_code=400, detail=f"Unable to update translation for {payload.target_lang}.")
    return {"message": f"Translation for [{payload.target_lang}] updated successfully."}

@router.post("/jobs/{job_id}/generate-speech")
async def generate_speech(
    job_id: str,
    payload: VoiceConsentRequest,
    background_tasks: BackgroundTasks
):
    """Step 7 & 8: Synthesizes dubbed speech tracks with consent and cloning checks."""
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")

    background_tasks.add_task(
        job_manager.process_step7_generate_speech,
        job_id,
        payload.consent_granted,
        payload.allow_synthetic_fallback,
    )
    return {"message": "Dubbed speech generation scheduled.", "status": "processing"}

@router.post("/jobs/{job_id}/lip-sync")
async def run_lip_sync(
    job_id: str,
    background_tasks: BackgroundTasks
):
    """Step 9 & 10: Generates lip-synced videos for each target language."""
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")

    background_tasks.add_task(job_manager.process_step9_lipsync_and_export, job_id)
    return {"message": "Lip-sync synthesis scheduled.", "status": "processing"}

@router.get("/jobs/{job_id}/original-video")
async def get_original_video(job_id: str):
    """Streams the processed source segment (first <=30s) aligned for side-by-side comparison."""
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    proc_path = Path(job.get("video_path", ""))
    full_path = Path(job.get("original_video_path", ""))
    video_path = proc_path if proc_path.exists() else full_path
    if not video_path.exists():
        raise HTTPException(status_code=404, detail="Video file not found.")
    return FileResponse(str(video_path), media_type="video/mp4")

@router.get("/jobs/{job_id}/full-video")
async def get_full_video(job_id: str):
    """Streams the full uploaded video before 30s trimming."""
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    video_path = Path(job.get("original_video_path") or job["video_path"])
    if not video_path.exists():
        raise HTTPException(status_code=404, detail="Full video file not found.")
    return FileResponse(str(video_path), media_type="video/mp4")

@router.get("/jobs/{job_id}/thumbnail")
async def get_job_thumbnail(job_id: str):
    """Returns (and caches) a representative JPEG thumbnail frame for a dubbing job."""
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    job_dir = Path(job["job_dir"])
    thumb_path = job_dir / "thumbnail.jpg"
    if not thumb_path.exists():
        preview_src = job_dir / "face_preview.jpg"
        if preview_src.exists():
            shutil.copy(preview_src, thumb_path)
        else:
            vid_src = Path(job.get("video_path", ""))
            if not vid_src.exists():
                vid_src = Path(job.get("original_video_path", ""))
            if vid_src.exists():
                cap = cv2.VideoCapture(str(vid_src))
                ok, frame = cap.read()
                if ok:
                    cv2.imwrite(str(thumb_path), frame)
                cap.release()
    if not thumb_path.exists():
        raise HTTPException(status_code=404, detail="Thumbnail unavailable.")
    return FileResponse(str(thumb_path), media_type="image/jpeg")

@router.get("/jobs/{job_id}/video/{lang}")
async def get_dubbed_video(job_id: str, lang: str, download: bool = False):
    """Streams inline for video players or serves safe attachment filename when download=true."""
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    vid_path = Path(job["job_dir"]) / f"dubbed_{lang}.mp4"
    if not vid_path.exists() or vid_path.stat().st_size == 0:
        raise HTTPException(status_code=404, detail=f"Dubbed video for [{lang}] not found.")
    if download:
        raw_stem = Path(job.get("original_filename") or "video").stem
        safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", raw_stem).strip("_") or "video"
        safe_filename = f"multidub_{lang}_{safe_stem}.mp4"
        return FileResponse(
            str(vid_path),
            media_type="video/mp4",
            filename=safe_filename,
        )
    return FileResponse(str(vid_path), media_type="video/mp4")

@router.get("/jobs/{job_id}/audio/{lang}")
async def get_audio_track(job_id: str, lang: str):
    """Step 8: Streams generated audio track for preview before lip-syncing."""
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    audio_path = Path(job["job_dir"]) / f"mixed_{lang}.wav"
    if not audio_path.exists():
        audio_path = Path(job["job_dir"]) / f"speech_{lang}.wav"
    if not audio_path.exists():
        raise HTTPException(status_code=404, detail=f"Audio track for [{lang}] not found.")
    return FileResponse(str(audio_path), media_type="audio/wav")

@router.delete("/jobs/{job_id}")
async def discard_job(job_id: str):
    """Data Privacy: Permanently purges all job media and transcript files."""
    success = job_manager.discard_job(job_id)
    if not success:
        raise HTTPException(status_code=404, detail="Job not found or already purged.")
    return {"message": "Job media and transcripts have been permanently deleted from server."}
