from typing import List, Dict, Optional, Any
from pydantic import BaseModel, Field

class FaceTrackCandidate(BaseModel):
    track_id: int
    bbox: List[int]              # [x, y, w, h] in pixels
    norm_bbox: List[float]       # [nx, ny, nw, nh] normalized 0..1 for UI overlays
    frame_width: int
    frame_height: int
    presence_ratio: float
    mean_area_ratio: float
    mean_confidence: float
    mouth_motion_score: float = 0.0
    av_sync_score: float = 0.0
    speaker_score: float = 0.0
    is_likely_static: bool = False
    classification: str = "person"  # "active_speaker", "person_silent", "static_background_object"
    label: str = "Person 1"

class FaceCheckResult(BaseModel):
    is_valid: bool
    face_presence_ratio: float
    max_simultaneous_faces: int
    frames_inspected: int
    error_code: Optional[str] = None
    message: str
    sample_bbox: Optional[List[int]] = None  # [x, y, w, h] of the selected speaker
    verification_status: str = "single_speaker_verified"
    selection_required: bool = False
    multiple_active_speakers_warning: bool = False
    detected_face_tracks: int = 0
    active_speaker_tracks: int = 0
    static_objects_ignored: int = 0
    estimated_audio_voices: int = 1
    selected_track_id: Optional[int] = None
    face_candidates: List[FaceTrackCandidate] = []
    preview_image_url: Optional[str] = None
    preview_frame_timestamp: float = 0.0

class SpeakerSelectionRequest(BaseModel):
    track_id: int

class AuthRegisterRequest(BaseModel):
    name: str
    email: str
    password: str

class AuthLoginRequest(BaseModel):
    email: str
    password: str

class TranscriptSegment(BaseModel):
    id: int
    start: float
    end: float
    text: str

class TranscriptPayload(BaseModel):
    text: str
    language: str
    confidence: Optional[float] = 0.95
    segments: List[TranscriptSegment] = []

class TranslationItem(BaseModel):
    target_lang: str
    text: str
    segments: List[TranscriptSegment] = []

class TranslationUpdateRequest(BaseModel):
    target_lang: str
    text: str

class TargetSelectionRequest(BaseModel):
    target_languages: List[str]

class VoiceConsentRequest(BaseModel):
    consent_granted: bool = Field(..., description="User explicit consent for voice cloning")
    allow_synthetic_fallback: bool = Field(
        default=False,
        description="Whether user explicitly allows a standard synthetic voice when voice preservation is unavailable"
    )
    retain_local_only: bool = True
    terms_accepted: bool = True

class AudioTrackInfo(BaseModel):
    target_lang: str
    # audio_path intentionally excluded from API responses (local filesystem path)
    audio_url: str = ""
    duration: float
    voice_type: str  # "cloned" or "synthetic_fallback"
    voice_preserved: bool = False
    engine: str
    notice: str
    ready: bool = True

class VoiceReferenceInfo(BaseModel):
    start_seconds: float
    end_seconds: float
    duration_seconds: float
    from_beyond_30s: bool = False
    estimated_pitch_hz: Optional[float] = None
    voice_register: str = "unknown"  # "male_range", "female_range", "unknown"
    snr_score: float = 0.0
    notes: str = ""

class VideoDubResult(BaseModel):
    target_lang: str
    video_url: str
    audio_url: str
    duration: float
    voice_type: str
    voice_preserved: bool = False
    lip_sync_engine: str
    message: str
    ready: bool = True

class JobStatusResponse(BaseModel):
    job_id: str
    current_step: int  # 1 through 10
    total_steps: int = 10
    step_name: str
    progress_percent: int
    status: str  # "processing", "ready_for_user", "completed", "failed"
    error: Optional[str] = None
    
    # Media paths and URLs
    video_filename: Optional[str] = None
    video_url: Optional[str] = None
    full_video_url: Optional[str] = None
    duration: Optional[float] = None               # Processed clip duration (<= 30s)
    source_duration: Optional[float] = None        # Full uploaded video duration
    was_trimmed_to_30s: bool = False
    duration_notice: Optional[str] = None
    
    # Verification & Analysis
    face_check: Optional[FaceCheckResult] = None
    voice_reference: Optional[VoiceReferenceInfo] = None
    
    # Source Language & Transcript
    detected_language: Optional[str] = None
    detected_language_confidence: Optional[float] = None   # 0.0–1.0; warn user if < 0.70
    source_language: Optional[str] = None
    transcript: Optional[TranscriptPayload] = None
    
    # Targets & Translations
    selected_targets: List[str] = []
    translations: Dict[str, TranslationItem] = {}
    
    # Audio Generation
    consent_confirmed: bool = False
    allow_synthetic_fallback: bool = False
    voice_cloning_availability: Dict[str, Any] = {}
    generated_audio: Dict[str, AudioTrackInfo] = {}
    
    # Final Outputs
    final_videos: Dict[str, VideoDubResult] = {}
    
    # Logs
    logs: List[str] = []
