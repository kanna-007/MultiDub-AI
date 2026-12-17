from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional
from backend.models.schemas import AudioTrackInfo


class VoicePreservationUnavailableError(RuntimeError):
    """
    Raised when cross-language voice cloning is required (allow_synthetic_fallback=False)
    but the configured model/environment does not support voice preservation for the target.
    """


class BaseVoiceAdapter(ABC):
    @abstractmethod
    async def synthesize(
        self,
        text: str,
        target_lang: str,
        reference_audio_path: Optional[Path],
        output_wav_path: Path,
        consent_granted: bool = False,
        prefer_cloning: bool = True,
        allow_synthetic_fallback: bool = False,
        voice_register: str = "unknown",
        estimated_pitch_hz: Optional[float] = None,
    ) -> AudioTrackInfo:
        """
        Synthesizes target language speech.
        If prefer_cloning is True, consent is granted, and the configured engine supports
        cross-lingual voice cloning for target_lang, it clones the speaker's vocal timbre.
        If voice preservation is unavailable and allow_synthetic_fallback is False,
        must raise VoicePreservationUnavailableError instead of silently substituting.
        """
        pass

    @abstractmethod
    def get_name(self) -> str:
        pass
