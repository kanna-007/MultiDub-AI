import logging
import subprocess
from pathlib import Path
from typing import Tuple, Optional
from backend.modules.lipsync.base import BaseLipSyncAdapter
from backend.modules.lipsync.audio_viseme import AudioVisemeLipSyncAdapter
from backend.models.schemas import FaceCheckResult
from backend.config import WAV2LIP_CHECKPOINT_PATH

logger = logging.getLogger(__name__)

class Wav2LipAdapter(BaseLipSyncAdapter):
    """
    Wav2Lip deep learning lip-synchronization adapter.
    Uses pre-trained Wav2Lip model when weights are provided, or seamlessly
    falls back to the audio-viseme expression-preserving engine.
    """
    def __init__(self, checkpoint_path: Optional[str] = None):
        self.checkpoint_path = checkpoint_path or WAV2LIP_CHECKPOINT_PATH
        self.fallback = AudioVisemeLipSyncAdapter()

    def sync(
        self,
        video_path: Path,
        audio_path: Path,
        output_video_path: Path,
        face_check: FaceCheckResult,
        speech_audio_path: Optional[Path] = None,
    ) -> Tuple[bool, str]:
        # Pre-check: Check if wav2lip checkpoint exists
        has_checkpoint = self.checkpoint_path and Path(self.checkpoint_path).exists()
        
        if has_checkpoint:
            try:
                logger.info(f"Executing Wav2Lip inference using {self.checkpoint_path}...")
                cmd = [
                    "python", "backend/modules/lipsync/wav2lip/inference.py",
                    "--checkpoint_path", str(self.checkpoint_path),
                    "--face", str(video_path),
                    "--audio", str(speech_audio_path or audio_path),
                    "--outfile", str(output_video_path)
                ]
                subprocess.run(cmd, capture_output=True, check=True)
                if output_video_path.exists() and output_video_path.stat().st_size > 0:
                    return True, "Wav2Lip (Neural Deep Learning)"
            except Exception as e:
                logger.warning(f"Wav2Lip inference error ({e}), reverting to viseme engine.")

        # Fallback to audio-viseme expression-preserving engine
        return self.fallback.sync(
            video_path,
            audio_path,
            output_video_path,
            face_check,
            speech_audio_path=speech_audio_path
        )

    def get_name(self) -> str:
        return "Wav2Lip Adapter"
