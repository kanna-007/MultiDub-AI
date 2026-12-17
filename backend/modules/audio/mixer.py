import subprocess
import logging
from pathlib import Path
from typing import Tuple, Optional

logger = logging.getLogger(__name__)


def mix_dubbed_audio(
    speech_wav: Path,
    ambient_wav: Path,
    output_mixed_wav: Path,
    speech_weight: float = 1.0,
    ambient_weight: float = 0.25,
    target_duration: Optional[float] = None,
) -> Tuple[bool, str]:
    """
    Blends generated dubbed speech with preserved background ambiance while strictly
    preserving t=0.000s timing alignment and matching `target_duration` (<=30s).
    """
    if not speech_wav.exists():
        return False, "Dubbed speech track missing."

    dur_args = ["-t", f"{target_duration:.4f}"] if (target_duration and target_duration > 0.5) else []
    trim_expr = f",atrim=0:{target_duration:.4f},asetpts=PTS-STARTPTS" if (target_duration and target_duration > 0.5) else ",asetpts=PTS-STARTPTS"

    if not ambient_wav.exists():
        cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", str(speech_wav),
            "-af", f"apad{trim_expr},aresample=async=1:first_pts=0",
            *dur_args,
            "-c:a", "pcm_s16le", "-ar", "44100", "-ac", "2",
            str(output_mixed_wav),
        ]
        try:
            subprocess.run(cmd, capture_output=True, text=True, check=True)
            return True, "Applied standalone dubbed speech (no ambient track)."
        except Exception as e:
            return False, f"Failed to encode speech track: {e}"

    # Preserve exact t=0 speech alignment (`normalize=0` prevents amix volume dipping;
    # padding speech tail with silence lets ambient bed continue cleanly across whole clip).
    filter_complex = (
        f"[0:a]aresample=44100,asetpts=PTS-STARTPTS,apad,volume={speech_weight}[speech];"
        f"[1:a]aresample=44100,asetpts=PTS-STARTPTS,apad,volume={ambient_weight}[ambient];"
        f"[speech][ambient]amix=inputs=2:duration=longest:normalize=0,"
        f"alimiter=limit=0.95{trim_expr}[out]"
    )

    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-i", str(speech_wav),
        "-i", str(ambient_wav),
        "-filter_complex", filter_complex,
        "-map", "[out]",
        *dur_args,
        "-acodec", "pcm_s16le",
        "-ac", "2",
        "-ar", "44100",
        str(output_mixed_wav),
    ]

    try:
        subprocess.run(cmd, capture_output=True, text=True, check=True)
        return True, "Successfully mixed dubbed speech with preserved background ambiance."
    except subprocess.CalledProcessError as e:
        logger.warning(f"FFmpeg audio mixing limiter failed ({e.stderr}); using fallback mix.")
        simple_cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", str(speech_wav),
            "-i", str(ambient_wav),
            "-filter_complex",
            f"[0:a]volume={speech_weight}[a0];[1:a]volume={ambient_weight}[a1];"
            f"[a0][a1]amix=inputs=2:duration=first:normalize=0{trim_expr}",
            *dur_args,
            "-acodec", "pcm_s16le", "-ac", "2", "-ar", "44100",
            str(output_mixed_wav),
        ]
        try:
            subprocess.run(simple_cmd, capture_output=True, text=True, check=True)
            return True, "Mixed dubbed audio with basic time-locked blending."
        except Exception as e2:
            return False, f"Audio mixing failed: {e2}"
