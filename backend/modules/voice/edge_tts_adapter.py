import re
import subprocess
import logging
from pathlib import Path
from typing import Optional
from backend.modules.voice.base import BaseVoiceAdapter
from backend.models.schemas import AudioTrackInfo
from backend.core.languages import get_language, get_language_registry

logger = logging.getLogger(__name__)

# Fallback voice when language-specific voice is unavailable or fails
SAFE_FALLBACK_VOICE = "en-US-GuyNeural"
SAFE_FALLBACK_VOICE_FEMALE = "en-US-JennyNeural"


class EdgeTTSVoiceAdapter(BaseVoiceAdapter):
    """
    Standard synthetic voice generator utilizing neural voices.
    Used ONLY when voice cloning is unavailable and the user explicitly chooses
    to proceed with a standard synthetic fallback. Always labels output honestly
    as `voice_preserved=False` / `synthetic_fallback`.
    """
    def __init__(self):
        self.registry = get_language_registry()

    async def _try_speak(self, text: str, voice_id: str, temp_mp3: Path) -> bool:
        """
        Attempts to synthesize text with edge-tts, validates non-empty audio file.
        """
        import edge_tts
        try:
            communicate = edge_tts.Communicate(text, voice_id)
            await communicate.save(str(temp_mp3))
            if temp_mp3.exists() and temp_mp3.stat().st_size > 512:
                return True
            logger.warning(f"Edge-TTS produced empty audio for voice '{voice_id}'.")
            if temp_mp3.exists():
                temp_mp3.unlink()
            return False
        except Exception as e:
            logger.warning(f"Edge-TTS error for voice '{voice_id}': {e}")
            if temp_mp3.exists():
                temp_mp3.unlink()
            return False

    @staticmethod
    def _sanitize_text(text: str, target_lang: str = "en") -> str:
        """
        Strips stray hallucinated scripts that cause Edge-TTS silence or garbled reading
        while preserving native characters for each target language.
        """
        tgt = (target_lang or "en").lower()
        latin_targets = {"en", "es", "fr", "de", "it", "pt", "nl", "pl", "tr", "sv", "vi", "id"}
        if tgt in latin_targets:
            blocked = [
                (0x0400, 0x04FF),  # Cyrillic
                (0x0600, 0x08FF),  # Arabic / Urdu
                (0x0900, 0x0D7F),  # Indic scripts
                (0x3040, 0x30FF),  # Kana
                (0xAC00, 0xD7AF),  # Hangul
                (0xFB50, 0xFEFF),  # Arabic presentation forms
            ]
            cleaned = "".join(
                ch for ch in text
                if not any(lo <= ord(ch) <= hi for lo, hi in blocked)
            )
        elif tgt in ("te", "ta", "kn"):
            ranges = {"te": (0x0C00, 0x0C7F), "ta": (0x0B80, 0x0BFF), "kn": (0x0C80, 0x0CFF)}
            lo, hi = ranges[tgt]
            cleaned = "".join(
                ch for ch in text
                if ord(ch) < 0x0250 or (lo <= ord(ch) <= hi) or ch in " \n\t.,!?;:'\"-()"
            )
        else:
            cleaned = text

        cleaned = re.sub(r'\s+', ' ', cleaned).strip()
        if len(cleaned) < 2:
            return "Audio generation fallback message: please review the translation text."
        return cleaned

    async def synthesize(
        self,
        text: str,
        target_lang: str,
        reference_audio_path: Optional[Path],
        output_wav_path: Path,
        consent_granted: bool = False,
        prefer_cloning: bool = True,
        allow_synthetic_fallback: bool = True,
        voice_register: str = "unknown",
        estimated_pitch_hz: Optional[float] = None,
    ) -> AudioTrackInfo:
        lang_cap = get_language(target_lang)
        if lang_cap:
            if voice_register == "female_range" and lang_cap.synthetic_fallback_voice_female:
                voice_id = lang_cap.synthetic_fallback_voice_female
            else:
                voice_id = lang_cap.synthetic_fallback_voice
            voice_label = lang_cap.synthetic_fallback_label
        else:
            voice_id = SAFE_FALLBACK_VOICE_FEMALE if voice_register == "female_range" else SAFE_FALLBACK_VOICE
            voice_label = "Standard Synthetic"

        clean_text = self._sanitize_text(text, target_lang)
        temp_mp3 = output_wav_path.with_suffix(".mp3")

        logger.info(f"Synthesizing standard synthetic speech ({voice_id}, register={voice_register}) for [{target_lang}]...")

        success = await self._try_speak(clean_text, voice_id, temp_mp3)
        if not success:
            fallback_voice = SAFE_FALLBACK_VOICE_FEMALE if voice_register == "female_range" else SAFE_FALLBACK_VOICE
            logger.warning(f"Retrying with safe fallback voice '{fallback_voice}'...")
            success = await self._try_speak(clean_text, fallback_voice, temp_mp3)

        if not success:
            fallback_msg = f"Audio generation fallback for {target_lang}. Please review translation text."
            await self._try_speak(fallback_msg, SAFE_FALLBACK_VOICE, temp_mp3)

        # Convert MP3 -> 44.1kHz mono WAV and trim leading/trailing MP3 silence
        # so lip-sync starts right on the first spoken syllable.
        if temp_mp3.exists() and temp_mp3.stat().st_size > 0:
            trim_filter = (
                "silenceremove=start_periods=1:start_duration=0:start_threshold=-42dB,"
                "areverse,"
                "silenceremove=start_periods=1:start_duration=0:start_threshold=-42dB,"
                "areverse"
            )
            cmd = [
                "ffmpeg", "-y", "-loglevel", "error",
                "-i", str(temp_mp3),
                "-af", trim_filter,
                "-acodec", "pcm_s16le",
                "-ac", "1",
                "-ar", "44100",
                str(output_wav_path)
            ]
            try:
                subprocess.run(cmd, capture_output=True, check=True)
                # Verify trimming didn't wipe short audio; fallback without trim if empty
                if not output_wav_path.exists() or output_wav_path.stat().st_size < 4096:
                    subprocess.run(
                        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(temp_mp3),
                         "-acodec", "pcm_s16le", "-ac", "1", "-ar", "44100", str(output_wav_path)],
                        capture_output=True, check=True
                    )
            except subprocess.CalledProcessError as e:
                logger.error(f"FFmpeg WAV conversion failed: {e.stderr}")
            finally:
                if temp_mp3.exists():
                    temp_mp3.unlink()
        else:
            logger.error("Edge-TTS produced no audio. Writing silence placeholder.")
            subprocess.run(
                ["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
                 "-t", "0.5", "-acodec", "pcm_s16le", str(output_wav_path)],
                capture_output=True
            )

        probe_cmd = [
            "ffprobe", "-v", "quiet",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(output_wav_path)
        ]
        try:
            dur_out = subprocess.run(probe_cmd, capture_output=True, text=True, check=True)
            duration = float(dur_out.stdout.strip())
        except Exception:
            duration = 4.0

        register_note = f" (pitch register: {voice_register.replace('_', ' ')})" if voice_register != "unknown" else ""
        notice = (
            f"Standard Synthetic Fallback ('{voice_label}'{register_note}): "
            "Does NOT preserve the original speaker's vocal timbre."
        )

        return AudioTrackInfo(
            target_lang=target_lang,
            audio_url="",
            duration=round(duration, 2),
            voice_type="synthetic_fallback",
            voice_preserved=False,
            engine=f"Edge-TTS ({voice_id})",
            notice=notice
        )

    def get_name(self) -> str:
        return "Edge-TTS Standard Synthetic Fallback"
