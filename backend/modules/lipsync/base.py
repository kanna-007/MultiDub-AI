from abc import ABC, abstractmethod
from pathlib import Path
from typing import Tuple, Optional
from backend.models.schemas import FaceCheckResult

class BaseLipSyncAdapter(ABC):
    @abstractmethod
    def sync(
        self,
        video_path: Path,
        audio_path: Path,
        output_video_path: Path,
        face_check: FaceCheckResult,
        speech_audio_path: Optional[Path] = None,
    ) -> Tuple[bool, str]:
        """
        Adjusts speaker's mouth movements in video_path to synchronize with audio_path
        (using optional clean speech_audio_path for accurate speech envelope tracking).
        Exports final dubbed video to output_video_path.
        Returns (success: bool, engine_name_or_message: str).
        """
        pass

    @abstractmethod
    def get_name(self) -> str:
        pass
