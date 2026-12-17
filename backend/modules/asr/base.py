from abc import ABC, abstractmethod
from pathlib import Path
from typing import Tuple, Optional
from backend.models.schemas import TranscriptPayload

class BaseASRAdapter(ABC):
    @abstractmethod
    def detect_language(self, audio_path: Path) -> Tuple[str, float]:
        """Detects spoken language code (e.g. 'en', 'es') and confidence (0.0 to 1.0)."""
        pass

    @abstractmethod
    def transcribe(self, audio_path: Path, language: Optional[str] = None) -> TranscriptPayload:
        """Transcribes audio and returns full text with timestamped segments."""
        pass

    @abstractmethod
    def get_name(self) -> str:
        """Returns the engine identifier name."""
        pass
