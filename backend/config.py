import os
from pathlib import Path

# Paths
BASE_DIR = Path(__file__).resolve().parent.parent
STORAGE_DIR = BASE_DIR / "storage"
UPLOADS_DIR = STORAGE_DIR / "uploads"
JOBS_DIR = STORAGE_DIR / "jobs"
SAMPLES_DIR = BASE_DIR / "samples"
FRONTEND_DIR = BASE_DIR / "frontend"

for directory in [UPLOADS_DIR, JOBS_DIR, SAMPLES_DIR]:
    directory.mkdir(parents=True, exist_ok=True)

# Processing Constraints
MAX_PROCESS_DURATION_SECONDS = 30.0  # Automatically process the first 30 seconds of longer videos
MIN_VIDEO_DURATION_SECONDS = 2.0
MAX_FILE_SIZE_BYTES = 200 * 1024 * 1024  # 200 MB upload size limit (separate from 30s processing window)
ALLOWED_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".webm"}

# Face Verification Settings
MIN_FACE_PRESENCE_RATIO = 0.65  # Face must be detected in at least 65% of sampled frames
MAX_SIMULTANEOUS_SPEAKERS = 1   # Strict single-speaker requirement
FACE_SAMPLE_FPS = 4             # Sample 4 frames per second for fast, reliable verification

# Audio Processing Defaults
BACKGROUND_AUDIO_REDUCTION_DB = -18  # Dialogue attenuation for background extraction
DEFAULT_DIALOGUE_VOLUME = 1.0        # Dubbed voice volume level
DEFAULT_BACKGROUND_VOLUME = 0.25     # Preserved ambient track balance

# API & Model Credentials (Optional - Gracefully degraded if missing)
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY", "")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
WAV2LIP_CHECKPOINT_PATH = os.getenv("WAV2LIP_CHECKPOINT_PATH", "")

# Privacy & Compliance
PRIVACY_STATEMENT = (
    "Consent & Privacy: Speech and video are processed strictly locally for this session. "
    "Voice cloning requires explicit permission from the speaker. Uploaded media is never used "
    "to train general models. Jobs and media can be permanently deleted with the Discard button."
)
