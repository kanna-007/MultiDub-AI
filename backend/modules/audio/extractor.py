import subprocess
import json
import logging
from pathlib import Path
from typing import Tuple, Dict, Any
from backend.config import MAX_PROCESS_DURATION_SECONDS, MIN_VIDEO_DURATION_SECONDS

logger = logging.getLogger(__name__)


def format_duration_human(seconds: float) -> str:
    """Formats seconds into readable duration text such as '2 minutes' or '1 minute 25 seconds'."""
    total_sec = max(0, int(round(seconds)))
    mins, secs = divmod(total_sec, 60)
    if mins == 0:
        return f"{secs} second{'s' if secs != 1 else ''}"
    if secs == 0:
        return f"{mins} minute{'s' if mins != 1 else ''}"
    return (
        f"{mins} minute{'s' if mins != 1 else ''} "
        f"{secs} second{'s' if secs != 1 else ''}"
    )


def _parse_fps(rate_str: str) -> float:
    """Safely parses an FFprobe fractional framerate string like '30000/1001'."""
    try:
        if "/" in rate_str:
            num, den = rate_str.split("/", 1)
            den_f = float(den)
            if den_f > 0:
                val = float(num) / den_f
                if 10.0 <= val <= 120.0:
                    return round(val, 3)
        val = float(rate_str)
        if 10.0 <= val <= 120.0:
            return round(val, 3)
    except Exception:
        pass
    return 30.0


def probe_video(video_path: Path) -> Dict[str, Any]:
    """Inspects video and audio stream parameters using ffprobe."""
    cmd = [
        "ffprobe",
        "-v", "quiet",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        str(video_path)
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        data = json.loads(result.stdout)

        fmt = data.get("format", {})
        streams = data.get("streams", [])
        duration = float(fmt.get("duration", 0.0) or 0.0)
        start_time = float(fmt.get("start_time", 0.0) or 0.0)
        v_streams = [s for s in streams if s.get("codec_type") == "video"]
        a_streams = [s for s in streams if s.get("codec_type") == "audio"]

        fps = 30.0
        if v_streams:
            raw_rate = v_streams[0].get("avg_frame_rate") or v_streams[0].get("r_frame_rate") or "30/1"
            fps = _parse_fps(raw_rate)
            # Round near-standard integer rates if very close; keep standard NTSC rates exact enough
            if fps < 12.0 or fps > 60.0:
                fps = 30.0

        return {
            "duration": duration,
            "start_time": start_time,
            "fps": fps,
            "has_video": len(v_streams) > 0,
            "has_audio": len(a_streams) > 0,
            "format": fmt,
            "streams": streams,
        }
    except Exception as e:
        logger.error(f"FFprobe error on {video_path}: {e}")
        return {"duration": 0.0, "start_time": 0.0, "fps": 30.0, "has_video": True, "has_audio": True}


def extract_audio(video_path: Path, output_wav_path: Path, max_seconds: float = MAX_PROCESS_DURATION_SECONDS) -> Tuple[bool, str, float]:
    """
    Extracts up to `max_seconds` of 16kHz mono 16-bit PCM WAV starting at t=0.
    Does NOT reject videos longer than 30s; returns the full probed duration.
    """
    if not video_path.exists():
        return False, f"Video file not found at {video_path}", 0.0

    probe = probe_video(video_path)
    duration = probe.get("duration", 0.0)

    if duration < MIN_VIDEO_DURATION_SECONDS:
        return False, f"Video duration ({duration:.1f}s) is too short (minimum {MIN_VIDEO_DURATION_SECONDS:.0f}s).", duration

    if not probe.get("has_audio"):
        return False, "The uploaded video has no audio track to transcribe or clone.", duration

    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-ss", "0",
        "-i", str(video_path),
        "-t", str(min(duration, max_seconds)),
        "-vn",
        "-af", "asetpts=PTS-STARTPTS",
        "-acodec", "pcm_s16le",
        "-ar", "16000",
        "-ac", "1",
        str(output_wav_path)
    ]

    try:
        subprocess.run(cmd, capture_output=True, text=True, check=True)
        return True, "Audio extracted successfully.", duration
    except subprocess.CalledProcessError as e:
        logger.error(f"FFmpeg extraction failed: {e.stderr}")
        return False, f"FFmpeg audio extraction failed: {e.stderr[:200]}", duration


def prepare_media_segments(
    original_video_path: Path,
    processed_video_path: Path,
    speech_30s_wav: Path,
    full_speech_wav: Path,
    max_process_seconds: float = MAX_PROCESS_DURATION_SECONDS,
) -> Dict[str, Any]:
    """
    Prepares timing-locked A/V assets for the dubbing pipeline:
    1. Probes full source duration (never rejects >30s uploads).
    2. Trims & normalizes video + audio from exact start t=0.0s to <= 30.0s CFR
       (`processed_video_path`) so frame indices map 1:1 to timestamps with zero VFR drift.
    3. Extracts 16kHz speech WAV (`speech_30s_wav`) directly from `processed_video_path`
       so audio and video share exact timestamps and duration.
    4. For videos > 30s, also extracts `full_speech_wav` (up to 300s) so voice-reference
       selection can find the cleanest speaker speech across the entire source video.
    """
    if not original_video_path.exists():
        return {"success": False, "message": f"Video file not found at {original_video_path}"}

    probe = probe_video(original_video_path)
    source_duration = float(probe.get("duration") or 0.0)
    target_fps = float(probe.get("fps") or 30.0)

    if source_duration < MIN_VIDEO_DURATION_SECONDS:
        return {
            "success": False,
            "source_duration": source_duration,
            "message": f"Video duration ({source_duration:.1f}s) is too short (minimum {MIN_VIDEO_DURATION_SECONDS:.0f}s).",
        }

    if not probe.get("has_video"):
        return {
            "success": False,
            "source_duration": source_duration,
            "message": "The uploaded file contains no readable video stream.",
        }

    if not probe.get("has_audio"):
        return {
            "success": False,
            "source_duration": source_duration,
            "message": "The uploaded video has no audio track to transcribe or clone.",
        }

    was_trimmed = source_duration > (max_process_seconds + 0.05)
    clip_limit = min(source_duration, max_process_seconds)

    # Normalize & trim video + audio together from the exact same start time (0.000s)
    # Using constant framerate (-fps_mode cfr) and explicit PTS reset prevents VFR drift
    # and keyframe start-PTS mismatch during lip-sync and export.
    trim_cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-ss", "0",
        "-i", str(original_video_path),
        "-t", f"{clip_limit:.3f}",
        "-fflags", "+genpts",
        "-fps_mode", "cfr",
        "-r", f"{target_fps:.3f}",
        "-vf", "setpts=PTS-STARTPTS",
        "-af", "asetpts=PTS-STARTPTS",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
        "-movflags", "+faststart",
        str(processed_video_path),
    ]

    try:
        subprocess.run(trim_cmd, capture_output=True, text=True, check=True)
    except subprocess.CalledProcessError as e:
        logger.error(f"FFmpeg trim/normalize failed: {e.stderr}")
        return {
            "success": False,
            "source_duration": source_duration,
            "message": f"FFmpeg failed while normalizing video/audio timeline: {e.stderr[:200]}",
        }

    # Probe the actual normalized 30s clip for exact duration and fps
    trimmed_probe = probe_video(processed_video_path)
    processed_duration = float(trimmed_probe.get("duration") or clip_limit)
    processed_fps = float(trimmed_probe.get("fps") or target_fps)

    # Extract 16kHz speech WAV directly from the trimmed CFR clip -> exact A/V sync
    extract_cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-i", str(processed_video_path),
        "-vn",
        "-af", "asetpts=PTS-STARTPTS",
        "-acodec", "pcm_s16le",
        "-ar", "16000",
        "-ac", "1",
        str(speech_30s_wav),
    ]
    try:
        subprocess.run(extract_cmd, capture_output=True, text=True, check=True)
    except subprocess.CalledProcessError as e:
        return {
            "success": False,
            "source_duration": source_duration,
            "message": f"Failed to extract aligned speech audio: {e.stderr[:200]}",
        }

    # If original video is longer than 30s, extract full speech audio (up to 300s)
    # solely to find the cleanest speaker voice reference segment.
    has_full_audio = False
    if was_trimmed:
        full_extract_cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-ss", "0",
            "-i", str(original_video_path),
            "-t", "300",
            "-vn",
            "-acodec", "pcm_s16le",
            "-ar", "16000",
            "-ac", "1",
            str(full_speech_wav),
        ]
        try:
            subprocess.run(full_extract_cmd, capture_output=True, text=True, check=True)
            has_full_audio = full_speech_wav.exists() and full_speech_wav.stat().st_size > 0
        except Exception as e:
            logger.warning(f"Full audio extraction for voice reference skipped ({e}); using 30s audio.")

    duration_notice = None
    if was_trimmed:
        human_dur = format_duration_human(source_duration)
        duration_notice = (
            f"This video is {human_dur} long ({source_duration:.1f}s). "
            f"We'll analyze it and process the first {int(max_process_seconds)} seconds."
        )

    return {
        "success": True,
        "source_duration": round(source_duration, 2),
        "processed_duration": round(processed_duration, 2),
        "fps": processed_fps,
        "was_trimmed_to_30s": was_trimmed,
        "duration_notice": duration_notice,
        "has_full_audio": has_full_audio,
        "message": "Video and audio prepared and time-locked.",
    }
