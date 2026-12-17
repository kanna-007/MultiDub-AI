import uuid
import aiohttp
import subprocess
import logging
from pathlib import Path
from backend.models.schemas import AudioTrackInfo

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


async def synthesize_elevenlabs(
    text: str,
    target_lang: str,
    reference_audio: Path,
    output_path: Path,
    api_key: str
) -> AudioTrackInfo:
    """
    Synthesizes speech using ElevenLabs Instant Voice Cloning + Multilingual v2:
    1. Creates a temporary cloned voice from the speaker's reference audio (/v1/voices/add).
    2. Generates target-language speech using that cloned voice ID (/v1/text-to-speech/{voice_id}).
    3. Converts to 44.1kHz PCM WAV and deletes the temporary voice from ElevenLabs for privacy.
    """
    if not reference_audio or not reference_audio.exists():
        raise RuntimeError("Missing speaker voice reference clip for ElevenLabs cloning.")

    logger.info(f"Creating ElevenLabs instant voice clone from {reference_audio.name} for [{target_lang}]...")
    headers = {"xi-api-key": api_key}
    temp_voice_id = None

    async with aiohttp.ClientSession() as session:
        try:
            # Step 1: Upload speaker reference audio to create temporary voice clone
            add_url = "https://api.elevenlabs.io/v1/voices/add"
            ref_bytes = reference_audio.read_bytes()
            form = aiohttp.FormData()
            form.add_field("name", f"polydub_{uuid.uuid4().hex[:8]}")
            form.add_field("remove_background_noise", "true")
            form.add_field(
                "files",
                ref_bytes,
                filename=reference_audio.name,
                content_type="audio/wav",
            )

            async with session.post(add_url, data=form, headers=headers) as add_resp:
                if add_resp.status != 200:
                    err_text = await add_resp.text()
                    raise RuntimeError(f"ElevenLabs /v1/voices/add failed ({add_resp.status}): {err_text}")
                add_data = await add_resp.json()
                temp_voice_id = add_data.get("voice_id")
                if not temp_voice_id:
                    raise RuntimeError("ElevenLabs /v1/voices/add did not return a voice_id.")

            # Step 2: Synthesize target language speech with the cloned speaker voice
            tts_url = f"https://api.elevenlabs.io/v1/text-to-speech/{temp_voice_id}"
            payload = {
                "text": text,
                "model_id": "eleven_multilingual_v2",
                "language_code": target_lang.lower(),
                "voice_settings": {
                    "stability": 0.48,
                    "similarity_boost": 0.88,
                    "style": 0.15,
                    "use_speaker_boost": True,
                }
            }
            tts_headers = {**headers, "Content-Type": "application/json"}
            async with session.post(tts_url, json=payload, headers=tts_headers) as resp:
                if resp.status != 200:
                    err_text = await resp.text()
                    raise RuntimeError(f"ElevenLabs TTS returned status {resp.status}: {err_text}")

                content = await resp.read()
                temp_mp3 = output_path.with_suffix(".mp3")
                with open(temp_mp3, "wb") as f:
                    f.write(content)

                cmd = [
                    "ffmpeg", "-y", "-loglevel", "error",
                    "-i", str(temp_mp3),
                    "-acodec", "pcm_s16le", "-ar", "44100", "-ac", "1",
                    str(output_path)
                ]
                subprocess.run(cmd, capture_output=True, check=True)
                if temp_mp3.exists():
                    temp_mp3.unlink()

                dur = _probe_wav_duration(output_path)
                return AudioTrackInfo(
                    target_lang=target_lang,
                    audio_url="",
                    duration=round(dur, 2),
                    voice_type="cloned",
                    voice_preserved=True,
                    engine="ElevenLabs Multilingual v2 (Instant Voice Cloning)",
                    notice=(
                        "Voice identity cloned from the source speaker's clearest reference audio "
                        "using ElevenLabs Instant Voice Cloning."
                    ),
                )
        finally:
            # Privacy: delete temporary voice clone from ElevenLabs immediately after synthesis
            if temp_voice_id:
                try:
                    del_url = f"https://api.elevenlabs.io/v1/voices/{temp_voice_id}"
                    async with session.delete(del_url, headers=headers) as _:
                        pass
                except Exception as del_err:
                    logger.warning(f"Failed to delete temporary ElevenLabs voice {temp_voice_id}: {del_err}")
