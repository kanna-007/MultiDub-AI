"""
High-Fidelity Audio-Driven Viseme Lip-Sync Engine (v4 — Time-Locked)
=====================================================================
Performs accurate, expression-preserving mouth synchronization driven directly
by the final target-language speech energy envelope.

Key Features:
1. Sample-Exact Audio/Video Timestamp Locking:
   Uses floating-point frame boundary indexing `[round(i * sr / fps) : round((i+1) * sr / fps)]`
   instead of integer sample truncation, eliminating cumulative timing drift across 30s clips.
2. Temporally Smoothed YuNet Landmark Tracking:
   Tracks 5-point landmarks every 2 frames with exponential smoothing and strict
   occlusion gating (skips deformation when face is hidden/turned away).
3. Clip-Calibrated Relative Mouth Openness:
   Calibrates closed vs open baseline luminance across the clip so bearded faces
   or mouth shadows do not invert open/close mouth detection.
4. Natural Articulation Without Blur-Oval Artifacts:
   Uses C1-continuous `cv2.remap` jaw-drop/lip-parting deformation paired with
   feather-soft inner crevice shading strictly bounded inside the parted lip gap.
"""

import cv2
import numpy as np
import subprocess
import wave
import logging
from pathlib import Path
from typing import Tuple, Optional

from backend.modules.lipsync.base import BaseLipSyncAdapter
from backend.models.schemas import FaceCheckResult
from backend.modules.face.verifier import YUNET_MODEL_PATH

logger = logging.getLogger(__name__)


class AudioVisemeLipSyncAdapter(BaseLipSyncAdapter):

    APERTURE_THRESHOLD = 0.08
    FACE_DETECT_INTERVAL = 2

    def __init__(self, model_path: Optional[Path] = None):
        self.model_path = model_path or YUNET_MODEL_PATH

    def _extract_audio_envelope(
        self, audio_path: Path, fps: float, num_frames: int
    ) -> np.ndarray:
        """
        Extracts a normalized, exact-timestamp RMS speech energy envelope [0, 1]
        aligned 1:1 with video frame index `i` at timestamp `[i/fps, (i+1)/fps]`.
        """
        temp_wav = audio_path.with_name(f"{audio_path.stem}_env.wav")
        try:
            subprocess.run(
                [
                    "ffmpeg", "-y", "-loglevel", "error",
                    "-i", str(audio_path),
                    "-af", "asetpts=PTS-STARTPTS",
                    "-ac", "1", "-ar", "16000", "-acodec", "pcm_s16le",
                    str(temp_wav),
                ],
                capture_output=True,
                check=True,
            )
            with wave.open(str(temp_wav), "rb") as wf:
                raw = wf.readframes(wf.getnframes())
            audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
        except Exception as e:
            logger.warning(f"Audio envelope extraction failed: {e}")
            return np.zeros(num_frames, dtype=np.float32)
        finally:
            if temp_wav.exists():
                temp_wav.unlink(missing_ok=True)

        if len(audio) == 0 or num_frames <= 0:
            return np.zeros(max(1, num_frames), dtype=np.float32)

        srate = 16000.0
        rms = np.zeros(num_frames, dtype=np.float32)
        for i in range(num_frames):
            s0 = int(round(i * srate / fps))
            s1 = int(round((i + 1) * srate / fps))
            if s1 <= s0:
                s1 = s0 + 1
            if s0 >= len(audio):
                rms[i] = 0.0
            else:
                chunk = audio[s0:min(len(audio), s1)]
                rms[i] = float(np.sqrt(np.mean(chunk ** 2) + 1e-6))

        # Focus dynamic normalization on active voiced frames (> very quiet tail)
        nonzero = rms[rms > 50.0]
        if len(nonzero) == 0:
            return np.zeros(num_frames, dtype=np.float32)

        noise_floor = float(np.percentile(rms, 12))
        clean_rms = np.maximum(0.0, rms - noise_floor)
        active_clean = clean_rms[clean_rms > 1e-3]
        if len(active_clean) == 0:
            return np.zeros(num_frames, dtype=np.float32)

        p92 = float(np.percentile(active_clean, 92))
        if p92 < 1e-4:
            p92 = 1.0

        raw_env = np.clip(clean_rms / (p92 * 0.90), 0.0, 1.0)
        # Gate very low breath/room noise to clean closed mouth (0.0)
        raw_env = np.where(raw_env < 0.08, 0.0, raw_env)
        raw_env = np.power(raw_env, 0.68)

        # Zero-lag symmetric-ish crisp attack (0.62) & controlled release (0.34)
        smoothed = np.empty_like(raw_env)
        smoothed[0] = raw_env[0]
        for i in range(1, len(raw_env)):
            curr = raw_env[i]
            prev = smoothed[i - 1]
            alpha = 0.62 if curr >= prev else 0.34
            smoothed[i] = alpha * curr + (1.0 - alpha) * prev

        return smoothed.astype(np.float32)

    @staticmethod
    def _refine_mouth_pose(
        frame: np.ndarray,
        fx: float, fy: float, fw: float, fh: float,
        rx_m: float, ry_m: float, lx_m: float, ly_m: float
    ) -> Tuple[float, float, float]:
        """
        Computes accurate 2D mouth center and width anchored strongly to YuNet mouth
        corner landmarks with mild chromatic refinement.
        """
        lm_cx = 0.5 * (rx_m + lx_m)
        lm_cy = 0.5 * (ry_m + ly_m)
        px = 0.80 * lm_cx + 0.20 * (fx + 0.5 * fw)
        py = 0.82 * lm_cy + 0.18 * (fy + 0.74 * fh)

        sx0 = max(0, int(px - fw * 0.22))
        sx1 = min(frame.shape[1], int(px + fw * 0.22))
        sy0 = max(0, int(py - fh * 0.12))
        sy1 = min(frame.shape[0], int(py + fh * 0.12))
        mw_lm = float(np.hypot(lx_m - rx_m, ly_m - ry_m))
        mw = float(np.clip(mw_lm, fw * 0.26, fw * 0.46))

        if sx1 - sx0 < 12 or sy1 - sy0 < 8:
            return px, py, mw

        win = frame[sy0:sy1, sx0:sx1].astype(np.float32)
        skin_ref = np.median(
            np.vstack([win[0:2, :, :].reshape(-1, 3), win[:, 0:2, :].reshape(-1, 3)]),
            axis=0
        )
        diff = np.linalg.norm(win - skin_ref, axis=2)

        yy, xx = np.mgrid[sy0:sy1, sx0:sx1].astype(np.float32)
        prior = np.exp(-(((xx - px) / (fw * 0.16)) ** 2 + ((yy - py) / (fh * 0.08)) ** 2))
        score = (diff ** 1.4) * prior
        mx_s = np.max(score)
        if mx_s < 1e-3:
            return px, py, mw

        w_mask = np.where(score >= mx_s * 0.40, score, 0.0)
        s_sum = float(np.sum(w_mask)) + 1e-6
        chrom_cx = float(np.sum(xx * w_mask) / s_sum)
        chrom_cy = float(np.sum(yy * w_mask) / s_sum)

        cx = 0.25 * chrom_cx + 0.75 * px
        cy = 0.25 * chrom_cy + 0.75 * py
        return cx, cy, mw

    @staticmethod
    def _measure_raw_darkness(
        frame: np.ndarray, mcx: float, mcy: float, mw: float
    ) -> float:
        """
        Measures inner-mouth cavity darkness ratio tightly inside the central lip line,
        minimizing interference from upper-lip facial hair or chin shadows.
        """
        h, w = frame.shape[:2]
        x0 = max(0, int(mcx - mw * 0.25))
        x1 = min(w, int(mcx + mw * 0.25))
        y0 = max(0, int(mcy - mw * 0.11))
        y1 = min(h, int(mcy + mw * 0.12))
        if x1 - x0 < 6 or y1 - y0 < 4:
            return 0.0
        patch = cv2.cvtColor(frame[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY).astype(np.float32)
        edge_lum = max(35.0, float(np.percentile(patch, 88)))
        return float(np.mean(patch < edge_lum * 0.48))

    @staticmethod
    def _select_target_face(
        faces,
        ref_fx: float,
        ref_fy: float,
        ref_fw: float,
        ref_fh: float,
        min_conf: float = 0.55,
    ) -> Optional[np.ndarray]:
        """
        Matches YuNet face detections strictly against the selected speaker track
        so background posters, wall photos, or other nearby people never hijack lip-sync.
        """
        if faces is None or len(faces) == 0:
            return None
        ref_cx = ref_fx + 0.5 * ref_fw
        ref_cy = ref_fy + 0.5 * ref_fh
        ref_area = max(1.0, ref_fw * ref_fh)
        scale = max(ref_fw, ref_fh, 1.0)

        best_row = None
        best_score = -1.0
        for r in faces:
            conf = float(r[14]) if len(r) > 14 else 1.0
            if conf < min_conf:
                continue
            bx, by, bw, bh = float(r[0]), float(r[1]), float(r[2]), float(r[3])
            area = max(1.0, bw * bh)
            size_ratio = min(area, ref_area) / max(area, ref_area)
            if size_ratio < 0.28:
                continue
            cx = bx + 0.5 * bw
            cy = by + 0.5 * bh
            norm_dist = float(np.hypot(cx - ref_cx, cy - ref_cy) / scale)
            if norm_dist > 1.35:
                continue

            ix1 = max(ref_fx, bx)
            iy1 = max(ref_fy, by)
            ix2 = min(ref_fx + ref_fw, bx + bw)
            iy2 = min(ref_fy + ref_fh, by + bh)
            inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
            iou = inter / max(1.0, ref_area + area - inter)
            score = iou + max(0.0, 1.35 - norm_dist) * 0.7 + size_ratio * 0.4
            if score > best_score:
                best_score = score
                best_row = r

        return best_row

    def _calibrate_mouth_baseline(
        self, video_path: Path, detector, default_bbox: list, width: int, height: int
    ) -> Tuple[float, float]:
        """
        Quickly scans ~20 evenly distributed frames to establish the speaker's own
        closed-mouth darkness baseline vs open-mouth peak so dark facial hair does
        not misclassify closed mouths as open. Locked strictly to `default_bbox`.
        """
        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            return 0.04, 0.38
        n_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if n_frames <= 0:
            cap.release()
            return 0.04, 0.38

        ref_fx, ref_fy, ref_fw, ref_fh = [float(v) for v in default_bbox]
        mcx, mcy, mw = ref_fx + ref_fw * 0.50, ref_fy + ref_fh * 0.74, ref_fw * 0.35
        samples = []
        indices = np.linspace(0, max(0, n_frames - 1), num=min(20, n_frames), dtype=int)

        for idx in indices:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(idx))
            ret, frm = cap.read()
            if not ret:
                continue
            if detector is not None:
                _, faces = detector.detect(frm)
                r = self._select_target_face(faces, ref_fx, ref_fy, ref_fw, ref_fh, min_conf=0.55)
                if r is not None:
                    mcx, mcy, mw = self._refine_mouth_pose(
                        frm, float(r[0]), float(r[1]), float(r[2]), float(r[3]),
                        float(r[10]), float(r[11]), float(r[12]), float(r[13])
                    )
            samples.append(self._measure_raw_darkness(frm, mcx, mcy, mw))
        cap.release()

        if len(samples) < 4:
            return 0.04, 0.38
        closed_ref = float(np.percentile(samples, 15))
        open_ref = float(np.percentile(samples, 92))
        if open_ref - closed_ref < 0.06:
            return closed_ref, closed_ref + 0.25
        return closed_ref, open_ref

    def _apply_viseme_deformation(
        self,
        frame: np.ndarray,
        mcx: float,
        mcy: float,
        mw: float,
        nose_y: float,
        target_open: float,
        orig_open: float,
    ) -> np.ndarray:
        """
        Applies smooth spatial lip deformation plus a subtle feather-edged inner oral
        crevice shadow strictly inside the parted gap when opening lips.
        """
        h, w = frame.shape[:2]
        rx = max(14.0, float(mw) * 0.85)
        dist_nose = max(12.0, float(mcy - nose_y))
        ry_up = min(float(mw) * 0.42, dist_nose * 0.65)
        ry_dn = max(14.0, float(mw) * 0.68)

        x0 = max(0, int(mcx - rx - 2))
        x1 = min(w, int(mcx + rx + 3))
        y0 = max(0, int(mcy - ry_up - 2))
        y1 = min(h, int(mcy + ry_dn + 3))
        if x1 - x0 < 16 or y1 - y0 < 12:
            return frame

        roi = frame[y0:y1, x0:x1]
        rh, rw = roi.shape[:2]
        lcx = np.float32(mcx - x0)
        lcy = np.float32(mcy - y0)

        xs = (np.arange(rw, dtype=np.float32) - lcx) / np.float32(rx)
        dy_px = np.arange(rh, dtype=np.float32) - lcy
        ys = np.where(dy_px < 0, dy_px / np.float32(ry_up), dy_px / np.float32(ry_dn))
        u, v = np.meshgrid(xs, ys)
        r2 = (u * u + v * v).astype(np.float32)

        map_x = np.broadcast_to(np.arange(rw, dtype=np.float32)[None, :], (rh, rw)).copy()
        map_y = np.broadcast_to(np.arange(rh, dtype=np.float32)[:, None], (rh, rw)).copy()

        delta = target_open - orig_open

        if delta < -0.12:
            # Gently bring parted lips together during dubbed silence
            amt = min(1.0, (-delta) * 1.10)
            h_bell = (np.maximum(np.float32(0.0), np.float32(1.0) - u * u) ** np.float32(1.4)).astype(np.float32)
            in_circle = np.maximum(np.float32(0.0), np.float32(1.0) - r2)
            v_taper = np.where(v < 0, np.exp(np.float32(-3.4) * (v * v)), np.exp(np.float32(-1.35) * (v * v))).astype(np.float32)
            jaw_bias = np.where(v >= 0, np.float32(1.0), np.float32(0.45))
            scale_v = np.where(v >= 0, np.float32(ry_dn), np.float32(ry_up))
            sign_smooth = np.tanh(v * np.float32(8.5)).astype(np.float32)
            shift_px = sign_smooth * np.float32(0.75 * amt) * scale_v * jaw_bias * h_bell * v_taper * (in_circle ** np.float32(0.65))
            map_y = (map_y + shift_px).astype(np.float32)
            warped = cv2.remap(roi, map_x, np.clip(map_y, 0, rh - 1), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            frame[y0:y1, x0:x1] = warped

        elif target_open > 0.12 and delta > 0.08:
            # Open lips with anatomical jaw drop
            open_amt = min(1.0, delta * 1.15)
            cav_rx_px = max(3.0, mw * 0.30)
            cav_ry_px = max(1.5, mw * 0.14 * open_amt)

            h_taper = (np.maximum(np.float32(0.0), np.float32(1.0) - (u / np.float32(0.60)) ** 2) ** np.float32(1.25)).astype(np.float32)
            v_off = v - np.float32(0.03)
            jaw_bias = np.where(v_off >= 0, np.float32(1.0), np.float32(0.32))
            v_env = np.exp(np.float32(-2.3) * (v_off ** 2)).astype(np.float32)
            in_circle = np.maximum(np.float32(0.0), np.float32(1.0) - r2)
            push_px = (-np.tanh(v_off * np.float32(5.2)) * np.float32(cav_ry_px * 1.45) * jaw_bias * h_taper * v_env * (in_circle ** np.float32(0.55))).astype(np.float32)
            map_y = (map_y + push_px).astype(np.float32)
            warped = cv2.remap(roi, map_x, np.clip(map_y, 0, rh - 1), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

            # Subtle, feather-soft inner oral shadow strictly inside the parted gap
            if open_amt > 0.22 and cav_ry_px >= 1.8:
                c_y = float(lcy + cav_ry_px * 0.20)
                dx_n = (np.arange(rw, dtype=np.float32)[None, :] - lcx) / np.float32(cav_rx_px)
                dy_n = (np.arange(rh, dtype=np.float32)[:, None] - np.float32(c_y)) / np.float32(cav_ry_px)
                lens_d = (dx_n * dx_n) + (np.abs(dy_n) / np.maximum(np.float32(0.08), np.float32(1.0) - dx_n * dx_n * np.float32(0.35))) ** np.float32(2.0)
                inner_mask = np.clip((np.float32(1.0) - lens_d), 0.0, 1.0) ** np.float32(1.7)
                inner_mask = (inner_mask * np.float32(0.58 * open_amt)).astype(np.float32)

                lip_sample = warped[max(0, int(lcy) - 2):min(rh, int(lcy) + 3), max(0, int(lcx) - int(mw * 0.22)):min(rw, int(lcx) + int(mw * 0.22))]
                base_bgr = np.median(lip_sample.reshape(-1, 3), axis=0) if lip_sample.size else np.array([45.0, 40.0, 50.0])
                cavity_bgr = np.clip(base_bgr * np.float32(0.24), 14.0, 42.0).astype(np.float32)
                m3 = inner_mask[:, :, None]
                warped = np.clip(warped.astype(np.float32) * (np.float32(1.0) - m3) + cavity_bgr * m3, 0, 255).astype(np.uint8)

            frame[y0:y1, x0:x1] = warped

        return frame

    def sync(
        self,
        video_path: Path,
        audio_path: Path,
        output_video_path: Path,
        face_check: FaceCheckResult,
        speech_audio_path: Optional[Path] = None,
    ) -> Tuple[bool, str]:
        if not video_path.exists():
            return False, f"Video not found: {video_path}"
        if not audio_path.exists():
            return False, f"Dubbed audio not found: {audio_path}"

        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            return False, "Could not open source video stream."

        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        if fps < 10.0 or fps > 120.0:
            fps = 30.0
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 640)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 480)

        # Always drive lip movements from the final generated target-language speech track
        # that is embedded in `audio_path` (`mixed_{tgt}.wav`), never from source audio.
        timing_audio = speech_audio_path if (speech_audio_path and speech_audio_path.exists()) else audio_path
        envelope = self._extract_audio_envelope(timing_audio, fps, max(total_frames, 1))

        detector = None
        if self.model_path.exists():
            try:
                detector = cv2.FaceDetectorYN_create(
                    str(self.model_path), "", (width, height),
                    score_threshold=0.5, nms_threshold=0.3,
                )
                detector.setInputSize((width, height))
            except Exception as e:
                logger.warning(f"YuNet init failed in lip-sync: {e}")

        default_bbox = face_check.sample_bbox or [int(width * 0.25), int(height * 0.20), int(width * 0.50), int(height * 0.50)]
        closed_ref, open_ref = self._calibrate_mouth_baseline(video_path, detector, default_bbox, width, height)

        ffmpeg_cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-fflags", "+genpts",
            "-f", "rawvideo", "-vcodec", "rawvideo",
            "-s", f"{width}x{height}",
            "-pix_fmt", "bgr24",
            "-r", f"{fps:.3f}",
            "-i", "-",
            "-i", str(audio_path),
            "-map", "0:v", "-map", "1:a",
            "-af", "asetpts=PTS-STARTPTS,apad",
            "-c:v", "libx264", "-preset", "fast", "-crf", "17",
            "-fps_mode", "cfr", "-r", f"{fps:.3f}",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart",
            "-shortest",
            str(output_video_path),
        ]
        try:
            proc = subprocess.Popen(
                ffmpeg_cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception as e:
            cap.release()
            return False, f"Failed to spawn FFmpeg video encoder: {e}"

        fx, fy, fw, fh = [float(v) for v in default_bbox]
        nose_y = fy + fh * 0.52
        mcx = fx + fw * 0.50
        mcy = fy + fh * 0.74
        mw = fw * 0.35

        face_visible = True
        frames_since_last_detect = 0
        lm_smooth = 0.45

        frame_idx = 0
        while True:
            ret, frame = cap.read()
            if not ret:
                break

            target_open = float(envelope[frame_idx]) if frame_idx < len(envelope) else 0.0

            if detector is not None and (frame_idx % self.FACE_DETECT_INTERVAL == 0 or frame_idx == 0):
                _, faces = detector.detect(frame)
                row = self._select_target_face(faces, fx, fy, fw, fh, min_conf=0.55)
                if row is not None:
                    n_fx, n_fy, n_fw, n_fh = float(row[0]), float(row[1]), float(row[2]), float(row[3])
                    n_nose_y = float(row[9])
                    n_mcx, n_mcy, n_mw = self._refine_mouth_pose(
                        frame, n_fx, n_fy, n_fw, n_fh,
                        float(row[10]), float(row[11]), float(row[12]), float(row[13])
                    )
                    if frame_idx == 0 or not face_visible:
                        fx, fy, fw, fh = n_fx, n_fy, n_fw, n_fh
                        mcx, mcy, mw, nose_y = n_mcx, n_mcy, n_mw, n_nose_y
                    else:
                        fx = lm_smooth * n_fx + (1.0 - lm_smooth) * fx
                        fy = lm_smooth * n_fy + (1.0 - lm_smooth) * fy
                        fw = lm_smooth * n_fw + (1.0 - lm_smooth) * fw
                        fh = lm_smooth * n_fh + (1.0 - lm_smooth) * fh
                        mcx = lm_smooth * n_mcx + (1.0 - lm_smooth) * mcx
                        mcy = lm_smooth * n_mcy + (1.0 - lm_smooth) * mcy
                        mw = lm_smooth * n_mw + (1.0 - lm_smooth) * mw
                        nose_y = lm_smooth * n_nose_y + (1.0 - lm_smooth) * nose_y
                    face_visible = True
                    frames_since_last_detect = 0
                else:
                    frames_since_last_detect += self.FACE_DETECT_INTERVAL
                    if frames_since_last_detect > 8:
                        face_visible = False

            raw_dark = self._measure_raw_darkness(frame, mcx, mcy, mw)
            orig_open = float(np.clip((raw_dark - closed_ref) / max(0.06, open_ref - closed_ref), 0.0, 1.0))

            delta = target_open - orig_open
            if face_visible and (abs(delta) > 0.08 or target_open > 0.12):
                frame = self._apply_viseme_deformation(frame, mcx, mcy, mw, nose_y, target_open, orig_open)

            try:
                proc.stdin.write(frame.tobytes())
            except Exception as e:
                logger.error(f"FFmpeg pipe write error at frame {frame_idx}: {e}")
                break

            frame_idx += 1

        cap.release()
        try:
            proc.stdin.close()
            proc.wait(timeout=45)
        except Exception as e:
            logger.error(f"FFmpeg encoder wait error: {e}")

        if not output_video_path.exists() or output_video_path.stat().st_size == 0:
            return False, "FFmpeg failed to produce the dubbed video file."

        return True, "Audio-Driven Viseme Lip-Sync v4 (Time-Locked, Expression Preserved)"

    def get_name(self) -> str:
        return "Audio-Driven Viseme Lip-Sync Engine v4"
