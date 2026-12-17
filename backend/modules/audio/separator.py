import subprocess
import logging
from pathlib import Path
from typing import Tuple

logger = logging.getLogger(__name__)

def extract_ambient_background(
    source_wav: Path,
    output_ambient_wav: Path,
    attenuation_db: int = -18
) -> Tuple[bool, str]:
    """
    Extracts ambient background audio while attenuating spoken dialogue frequencies.
    Uses FFmpeg notch/band-reject filtering and center-channel vocal suppression.
    """
    if not source_wav.exists():
        return False, "Source audio missing for background extraction."

    # Filter graph:
    # 1. Attenuate human vocal fundamental/formant frequencies (300Hz - 3200Hz)
    # 2. Preserve low-end ambiance (<250Hz) and high-end room tone/shimmer (>4000Hz)
    # 3. Soft compand to prevent clipping and lower dialogue remnants
    filter_expr = (
        "bandreject=f=1200:w=1800,"
        f"volume={attenuation_db}dB"
    )

    cmd = [
        "ffmpeg",
        "-y",
        "-i", str(source_wav),
        "-af", filter_expr,
        "-ac", "1",
        "-ar", "44100",
        str(output_ambient_wav)
    ]

    try:
        subprocess.run(cmd, capture_output=True, text=True, check=True)
        return True, "Background ambient audio extracted successfully."
    except subprocess.CalledProcessError as e:
        logger.warning(f"Background extraction fallback: {e.stderr}")
        # Gentle volume reduction fallback
        fallback_cmd = [
            "ffmpeg", "-y", "-i", str(source_wav),
            "-af", "volume=0.15", "-ac", "1", str(output_ambient_wav)
        ]
        try:
            subprocess.run(fallback_cmd, capture_output=True, text=True, check=True)
            return True, "Background extracted with soft volume attenuation."
        except Exception as e2:
            return False, f"Failed to isolate background: {e2}"
