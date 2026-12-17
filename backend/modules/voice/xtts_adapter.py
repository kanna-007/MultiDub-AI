import logging
import subprocess
from pathlib import Path
from typing import Optional
from backend.modules.voice.base import BaseVoiceAdapter, VoicePreservationUnavailableError
from backend.modules.voice.edge_tts_adapter import EdgeTTSVoiceAdapter
from backend.models.schemas import AudioTrackInfo
from backend.core.languages import get_language, get_runtime_voice_cloning_status
from backend.config import ELEVENLABS_API_KEY

logger = logging.getLogger(__name__)


def _probe_wav_duration(wav_path: Path, fallback: float = 4.0) -> float:
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(wav_path)],
            capture_output=True, text=True, check=True
        )
        return float(out.stdout.strip())
    except Exception:
        return fallback


class XTTSVoiceCloningAdapter(BaseVoiceAdapter):
    """
    Multilingual cross-lingual voice cloning adapter.
    Clones the speaker's vocal timbre from the selected clean reference clip into the target
    language using ElevenLabs Instant Voice Cloning or local Coqui XTTS-v2.
    Strictly enforces consent, language capability checks, and explicit user authorization
    before falling back to any standard synthetic voice.
    """
    def __init__(self):
        self.fallback_adapter = EdgeTTSVoiceAdapter()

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
        lang_cap = get_language(target_lang)
        lang_name = lang_cap.name if lang_cap else target_lang

        # 1. Explicit consent gate
        if not consent_granted:
            reason = (
                "Consent Not Provided: Voice cloning requires explicit permission from the speaker. "
                "Confirm consent or choose standard synthetic fallback."
            )
            if not allow_synthetic_fallback:
                raise VoicePreservationUnavailableError(reason)
            res = await self.fallback_adapter.synthesize(
                text=text,
                target_lang=target_lang,
                reference_audio_path=None,
                output_wav_path=output_wav_path,
                consent_granted=False,
                prefer_cloning=False,
                allow_synthetic_fallback=True,
                voice_register=voice_register,
                estimated_pitch_hz=estimated_pitch_hz,
            )
            res.notice = (
                "Consent not granted for voice cloning. Generated using user-approved standard synthetic "
                f"voice ({res.engine}); original speaker's voice is NOT preserved."
            )
            return res

        # 2. Verify whether target language & configured runtime model support voice cloning
        cloning_status = get_runtime_voice_cloning_status(target_lang)
        if not prefer_cloning or not cloning_status["can_clone_now"]:
            reason = cloning_status["reason"]
            if not allow_synthetic_fallback:
                raise VoicePreservationUnavailableError(
                    f"Voice preservation unavailable for {lang_name}: {reason}"
                )
            logger.info(f"User authorized synthetic fallback for [{target_lang}]: {reason}")
            res = await self.fallback_adapter.synthesize(
                text=text,
                target_lang=target_lang,
                reference_audio_path=None,
                output_wav_path=output_wav_path,
                consent_granted=True,
                prefer_cloning=False,
                allow_synthetic_fallback=True,
                voice_register=voice_register,
                estimated_pitch_hz=estimated_pitch_hz,
            )
            res.notice = (
                f"Voice preservation unavailable for {lang_name} ({reason}) — generated with standard synthetic "
                f"voice ({res.engine}) as authorized. Original speaker's voice is NOT preserved."
            )
            return res

        # 3. Try ElevenLabs Instant Voice Cloning when ELEVENLABS_API_KEY is configured
        if ELEVENLABS_API_KEY and lang_cap and lang_cap.elevenlabs_v2_supported:
            if reference_audio_path and reference_audio_path.exists():
                try:
                    from backend.modules.voice.elevenlabs_adapter import synthesize_elevenlabs
                    return await synthesize_elevenlabs(
                        text=text,
                        target_lang=target_lang,
                        reference_audio=reference_audio_path,
                        output_path=output_wav_path,
                        api_key=ELEVENLABS_API_KEY
                    )
                except Exception as e:
                    err_msg = f"ElevenLabs cloning failed for {lang_name}: {e}"
                    logger.warning(err_msg)
                    if not (lang_cap.xtts_v2_supported):
                        if not allow_synthetic_fallback:
                            raise VoicePreservationUnavailableError(err_msg)

        # 4. Try local Coqui XTTS-v2 installation
        if lang_cap and lang_cap.xtts_v2_supported and reference_audio_path and reference_audio_path.exists():
            xtts_lang = "zh-cn" if target_lang.lower() == "zh" else target_lang.lower()
            try:
                import torch
                from TTS.api import TTS
                logger.info(f"Executing local XTTS-v2 voice cloning for [{xtts_lang}] using {reference_audio_path.name}...")
                raw_xtts = output_wav_path.with_name(f"{output_wav_path.stem}_xtts_raw.wav")
                tts = TTS("tts_models/multilingual/multi-dataset/xtts_v2")
                tts.tts_to_file(
                    text=text,
                    speaker_wav=str(reference_audio_path),
                    language=xtts_lang,
                    file_path=str(raw_xtts)
                )
                # Normalize & trim leading/trailing silence cleanly
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-loglevel", "error",
                        "-i", str(raw_xtts),
                        "-af", "silenceremove=start_periods=1:start_duration=0:start_threshold=-42dB,areverse,silenceremove=start_periods=1:start_duration=0:start_threshold=-42dB,areverse",
                        "-acodec", "pcm_s16le", "-ar", "44100", "-ac", "1",
                        str(output_wav_path)
                    ],
                    capture_output=True, check=True
                )
                if raw_xtts.exists():
                    raw_xtts.unlink(missing_ok=True)

                dur = _probe_wav_duration(output_wav_path)
                return AudioTrackInfo(
                    target_lang=target_lang,
                    audio_url="",
                    duration=round(dur, 2),
                    voice_type="cloned",
                    voice_preserved=True,
                    engine="Coqui XTTS-v2 (Local Cloned)",
                    notice=f"Voice cloned successfully from speaker reference audio using local XTTS-v2 ({xtts_lang})."
                )
            except Exception as e:
                err_msg = f"Local XTTS-v2 synthesis failed for {lang_name}: {e}"
                logger.warning(err_msg)
                if not allow_synthetic_fallback:
                    raise VoicePreservationUnavailableError(err_msg)

        # Should only reach here if cloning failed unexpectedly and fallback is explicitly allowed
        if not allow_synthetic_fallback:
            raise VoicePreservationUnavailableError(cloning_status["reason"])

        res = await self.fallback_adapter.synthesize(
            text=text,
            target_lang=target_lang,
            reference_audio_path=None,
            output_wav_path=output_wav_path,
            consent_granted=True,
            prefer_cloning=False,
            allow_synthetic_fallback=True,
            voice_register=voice_register,
            estimated_pitch_hz=estimated_pitch_hz,
        )
        res.notice = (
            f"Voice cloning unavailable for {lang_name}; generated with authorized standard synthetic "
            f"voice ({res.engine}). Original speaker's voice is NOT preserved."
        )
        return res

    def get_name(self) -> str:
        return "XTTS-v2 / ElevenLabs Voice Cloning Engine"
