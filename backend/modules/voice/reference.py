"""
Speaker Voice Reference Extraction & Acoustic Profiling
Analyzes source audio (including speech beyond 30s when available) to select
the clearest, highest-SNR vocal segment for cross-language voice cloning and
measures speaker vocal register (F0 pitch) and active speech timestamps.
"""
import wave
import subprocess
import logging
from pathlib import Path
from typing import Tuple, Optional
import numpy as np
from backend.models.schemas import VoiceReferenceInfo

logger = logging.getLogger(__name__)


def _read_wav_16k(wav_path: Path) -> np.ndarray:
    with wave.open(str(wav_path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def _estimate_frame_f0(frame: np.ndarray, sr: int = 16000) -> float:
    """
    Lightweight autocorrelation pitch estimator for speech (75 Hz - 340 Hz).
    Returns 0.0 for unvoiced frames.
    """
    energy = float(np.mean(frame ** 2))
    if energy < 1e-4:
        return 0.0
    centered = frame - np.mean(frame)
    ac = np.correlate(centered, centered, mode="full")[len(centered) - 1:]
    if ac[0] <= 1e-8:
        return 0.0
    ac = ac / ac[0]
    min_lag = max(1, int(sr / 340.0))
    max_lag = min(len(ac) - 1, int(sr / 75.0))
    if max_lag <= min_lag:
        return 0.0
    seg = ac[min_lag:max_lag + 1]
    peak_idx = int(np.argmax(seg))
    peak_val = float(seg[peak_idx])
    if peak_val < 0.35:
        return 0.0
    return float(sr / (min_lag + peak_idx))


def _speech_clarity_metrics(samples: np.ndarray, sr: int = 16000) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Computes 50ms frame RMS, speech-band ratio (300-3400Hz / total), and clipping flags.
    """
    hop = int(sr * 0.05)  # 50 ms
    n_frames = max(1, len(samples) // hop)
    trimmed = samples[:n_frames * hop].reshape(n_frames, hop)

    rms = np.sqrt(np.mean(trimmed ** 2, axis=1) + 1e-9)
    clipped = np.mean(np.abs(trimmed) > 0.97, axis=1)

    freqs = np.fft.rfftfreq(hop, d=1.0 / sr)
    speech_mask = (freqs >= 300.0) & (freqs <= 3400.0)
    spec = np.abs(np.fft.rfft(trimmed * np.hanning(hop)[None, :], axis=1)) ** 2
    total_pow = np.sum(spec, axis=1) + 1e-9
    speech_pow = np.sum(spec[:, speech_mask], axis=1)
    clarity = speech_pow / total_pow

    return rms, clarity, clipped


def detect_active_speech_span(speech_wav_16k: Path) -> Tuple[float, float]:
    """
    Finds the start and end timestamps (seconds) of active spoken dialogue
    inside the processed <=30s speech clip so dubbed audio aligns naturally
    with when the speaker actually begins and finishes speaking.
    """
    if not speech_wav_16k.exists():
        return 0.0, 0.0
    try:
        samples = _read_wav_16k(speech_wav_16k)
    except Exception:
        return 0.0, 0.0

    sr = 16000
    dur = len(samples) / sr
    if dur < 0.5:
        return 0.0, dur

    rms, _, _ = _speech_clarity_metrics(samples, sr)
    noise_floor = float(np.percentile(rms, 15))
    peak_rms = float(np.percentile(rms, 95))
    threshold = max(noise_floor * 2.4, peak_rms * 0.14, 0.008)

    active = np.where(rms >= threshold)[0]
    if len(active) == 0:
        return 0.0, dur

    start_s = max(0.0, float(active[0]) * 0.05 - 0.08)
    end_s = min(dur, float(active[-1] + 1) * 0.05 + 0.12)
    return round(start_s, 3), round(end_s, 3)


def select_best_voice_reference(
    candidate_audio_path: Path,
    output_ref_wav: Path,
    min_window_sec: float = 5.0,
    max_window_sec: float = 12.0,
) -> VoiceReferenceInfo:
    """
    Scans `candidate_audio_path` (which may span beyond 30 seconds for long videos)
    to locate the clearest, least-noisy vocal window for voice cloning.
    Writes a cleaned 22.05kHz mono WAV to `output_ref_wav` and returns metadata.
    """
    samples = _read_wav_16k(candidate_audio_path)
    sr = 16000
    total_dur = len(samples) / sr

    if total_dur <= 0.5:
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(candidate_audio_path),
             "-acodec", "pcm_s16le", "-ar", "22050", "-ac", "1", str(output_ref_wav)],
            capture_output=True
        )
        return VoiceReferenceInfo(
            start_seconds=0.0,
            end_seconds=round(total_dur, 2),
            duration_seconds=round(total_dur, 2),
            from_beyond_30s=False,
            notes="Source audio very short; used entire clip as reference."
        )

    rms, clarity, clipped = _speech_clarity_metrics(samples, sr)
    hop_sec = 0.05
    noise_floor = max(1e-4, float(np.percentile(rms, 15)))
    peak_rms = max(noise_floor * 2.0, float(np.percentile(rms, 95)))
    speech_thresh = max(noise_floor * 2.2, peak_rms * 0.15, 0.008)

    win_sec = min(max_window_sec, max(min_window_sec, total_dur * 0.65))
    win_frames = max(10, int(win_sec / hop_sec))
    if win_frames >= len(rms):
        best_start_idx = 0
        best_end_idx = len(rms)
        best_snr = float(np.mean(rms) / noise_floor)
    else:
        step = max(1, int(0.5 / hop_sec))  # 0.5s sliding step
        best_score = -1.0
        best_start_idx = 0
        best_snr = 1.0

        for start_idx in range(0, len(rms) - win_frames + 1, step):
            end_idx = start_idx + win_frames
            w_rms = rms[start_idx:end_idx]
            w_clar = clarity[start_idx:end_idx]
            w_clip = clipped[start_idx:end_idx]

            active_mask = w_rms >= speech_thresh
            active_frac = float(np.mean(active_mask))
            if active_frac < 0.30:
                continue

            speech_level = float(np.mean(w_rms[active_mask]))
            snr = speech_level / noise_floor
            mean_clarity = float(np.mean(w_clar[active_mask]))
            clip_penalty = float(np.mean(w_clip)) * 4.0

            score = (snr * active_frac * (0.4 + mean_clarity)) - clip_penalty
            if score > best_score:
                best_score = score
                best_start_idx = start_idx
                best_snr = snr

        best_end_idx = min(len(rms), best_start_idx + win_frames)

    start_sec = round(best_start_idx * hop_sec, 2)
    end_sec = round(min(total_dur, best_end_idx * hop_sec), 2)
    ref_dur = round(max(0.5, end_sec - start_sec), 2)
    from_beyond_30s = end_sec > 30.05

    # Estimate speaker F0 pitch over clean voiced frames inside the selected reference
    f0_estimates = []
    start_sample = int(start_sec * sr)
    end_sample = min(len(samples), int(end_sec * sr))
    step_s = int(0.08 * sr)
    for pos in range(start_sample, max(start_sample, end_sample - 800), step_s):
        f0 = _estimate_frame_f0(samples[pos:pos + 800], sr)
        if 75.0 <= f0 <= 340.0:
            f0_estimates.append(f0)

    median_f0 = round(float(np.median(f0_estimates)), 1) if f0_estimates else None
    if median_f0 is None:
        register = "unknown"
    elif median_f0 >= 165.0:
        register = "female_range"
    else:
        register = "male_range"

    # Extract and lightly denoise/normalize reference audio (clean timbre reference)
    clean_cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-ss", f"{start_sec:.2f}",
        "-i", str(candidate_audio_path),
        "-t", f"{ref_dur:.2f}",
        "-af", "highpass=f=80,lowpass=f=7600,loudnorm=I=-18:TP=-1.5:LRA=9",
        "-acodec", "pcm_s16le",
        "-ar", "22050",
        "-ac", "1",
        str(output_ref_wav),
    ]
    try:
        subprocess.run(clean_cmd, capture_output=True, check=True)
    except Exception as e:
        logger.warning(f"Voice reference extraction cleanup failed ({e}); copying slice directly.")
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start_sec:.2f}",
             "-i", str(candidate_audio_path), "-t", f"{ref_dur:.2f}",
             "-acodec", "pcm_s16le", "-ar", "22050", "-ac", "1", str(output_ref_wav)],
            capture_output=True
        )

    loc_note = (
        f"Selected cleanest {ref_dur:.1f}s speaker reference from {start_sec:.1f}s–{end_sec:.1f}s "
        + ("(from beyond first 30s of source video)." if from_beyond_30s else "(within first 30s).")
    )
    if median_f0:
        loc_note += f" Estimated speaker pitch: ~{median_f0:.0f} Hz ({register.replace('_', ' ')})."

    return VoiceReferenceInfo(
        start_seconds=start_sec,
        end_seconds=end_sec,
        duration_seconds=ref_dur,
        from_beyond_30s=from_beyond_30s,
        estimated_pitch_hz=median_f0,
        voice_register=register,
        snr_score=round(float(best_snr), 2),
        notes=loc_note,
    )
