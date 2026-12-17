import wave
import logging
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
import cv2
import numpy as np

from backend.models.schemas import FaceCheckResult, FaceTrackCandidate
from backend.config import MIN_FACE_PRESENCE_RATIO

logger = logging.getLogger(__name__)

YUNET_MODEL_PATH = Path(__file__).parent / "face_detection_yunet_2023mar.onnx"


def _bbox_iou(b1: List[float], b2: List[float]) -> float:
    x1 = max(b1[0], b2[0])
    y1 = max(b1[1], b2[1])
    x2 = min(b1[0] + b1[2], b2[0] + b2[2])
    y2 = min(b1[1] + b1[3], b2[1] + b2[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if inter <= 0.0:
        return 0.0
    union = b1[2] * b1[3] + b2[2] * b2[3] - inter
    return float(inter / max(union, 1e-6))


def _estimate_audio_voice_count(audio_path: Optional[Path]) -> Tuple[int, Dict[str, Any]]:
    """
    Estimates how many distinct voices are actively speaking in the audio track
    using voiced chunk pitch (log2-F0), spectral envelope clustering, and
    temporal run persistence so a single expressive speaker is not split into two.
    """
    if not audio_path or not audio_path.exists():
        return 1, {"note": "audio_unavailable"}
    try:
        with wave.open(str(audio_path), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
            sr = wf.getframerate() or 16000
    except Exception as e:
        logger.warning(f"Audio voice count estimation skipped: {e}")
        return 1, {"error": str(e)}

    if not raw:
        return 1, {"note": "empty_audio"}

    s = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if len(s) < sr:
        return 1, {"note": "short_audio"}

    win = int(0.04 * sr)
    hop = int(0.02 * sr)
    n_short = max(1, (len(s) - win) // hop)
    rms = np.array([float(np.sqrt(np.mean(s[i * hop:i * hop + win] ** 2) + 1e-9)) for i in range(n_short)])
    noise_floor = float(np.percentile(rms, 15))
    thresh = max(noise_floor * 2.4, float(np.percentile(rms, 95)) * 0.16, 0.01)

    chunk_len = int(0.40 * sr)
    chunk_hop = int(0.20 * sr)
    f0s = []
    feats = []
    freqs = np.fft.rfftfreq(chunk_len, 1.0 / sr)
    edges = np.geomspace(150.0, 3800.0, 9)
    hann = np.hanning(chunk_len)

    for pos in range(0, max(1, len(s) - chunk_len), chunk_hop):
        c = s[pos:pos + chunk_len]
        if float(np.sqrt(np.mean(c ** 2))) < thresh:
            continue

        sub_f0 = []
        sub_step = int(0.02 * sr)
        sub_win = int(0.04 * sr)
        for k in range(0, len(c) - sub_win, sub_step):
            seg = c[k:k + sub_win]
            if float(np.sqrt(np.mean(seg ** 2))) < thresh:
                continue
            cen = seg - np.mean(seg)
            ac = np.correlate(cen, cen, mode="full")[len(cen) - 1:]
            if ac[0] <= 1e-8:
                continue
            ac /= ac[0]
            lo, hi = max(1, int(sr / 350.0)), min(len(ac) - 1, int(sr / 70.0))
            if hi <= lo:
                continue
            pk = int(np.argmax(ac[lo:hi + 1])) + lo
            if ac[pk] >= 0.45:
                sub_f0.append(sr / pk)
        if len(sub_f0) < 3:
            continue

        spec = np.abs(np.fft.rfft(c * hann)) ** 2 + 1e-9
        bands = np.array([
            np.log10(float(np.mean(spec[(freqs >= edges[b]) & (freqs < edges[b + 1])])) + 1e-9)
            for b in range(8)
        ])
        bands = (bands - np.mean(bands)) / (np.std(bands) + 1e-6)
        f0s.append(float(np.log2(np.median(sub_f0))))
        feats.append(bands)

    if len(f0s) < 10:
        return 1, {"voiced_chunks": len(f0s), "note": "insufficient_voiced_chunks"}

    f0_arr = np.array(f0s, dtype=np.float32)
    feat_arr = np.array(feats, dtype=np.float32)
    vec = np.hstack([
        ((f0_arr - np.mean(f0_arr)) / (np.std(f0_arr) + 1e-6))[:, None] * 3.0,
        feat_arr * 0.35,
    ])

    c1 = vec[int(np.argmin(f0_arr))].copy()
    c2 = vec[int(np.argmax(f0_arr))].copy()
    lbl = np.zeros(len(vec), dtype=bool)
    for _ in range(14):
        d1 = np.linalg.norm(vec - c1, axis=1)
        d2 = np.linalg.norm(vec - c2, axis=1)
        lbl = d2 < d1
        if np.any(~lbl):
            c1 = np.mean(vec[~lbl], axis=0)
        if np.any(lbl):
            c2 = np.mean(vec[lbl], axis=0)

    if not (np.any(lbl) and np.any(~lbl)):
        return 1, {"voiced_chunks": len(f0_arr), "note": "single_cluster"}

    frac_min = float(min(np.mean(lbl), 1.0 - np.mean(lbl)))
    min_count = int(min(np.sum(lbl), np.sum(~lbl)))
    f0_gap = abs(float(np.median(f0_arr[lbl]) - np.median(f0_arr[~lbl])))
    spec_gap = float(np.linalg.norm(np.mean(feat_arr[lbl], axis=0) - np.mean(feat_arr[~lbl], axis=0)))
    # Temporal turn persistence: 1.0 - fraction of consecutive chunks that flip speaker
    switches = int(np.sum(lbl[1:] != lbl[:-1]))
    persistence = 1.0 - (switches / max(1, len(lbl) - 1))

    both_substantial = frac_min >= 0.22 and min_count >= 5
    multi_voice = both_substantial and (
        f0_gap >= 0.62
        or (f0_gap >= 0.36 and persistence >= 0.72)
        or (f0_gap >= 0.35 and spec_gap >= 1.20 and persistence >= 0.65)
    )
    est = 2 if multi_voice else 1
    return est, {
        "voiced_chunks": int(len(f0_arr)),
        "f0_gap_oct": round(f0_gap, 3),
        "spec_gap": round(spec_gap, 3),
        "persistence": round(persistence, 3),
        "min_frac": round(frac_min, 2),
    }


def _extract_audio_energy_at_times(audio_path: Optional[Path], timestamps: List[float]) -> np.ndarray:
    """Samples normalized speech RMS energy at each frame timestamp."""
    if not audio_path or not audio_path.exists() or not timestamps:
        return np.zeros(len(timestamps), dtype=np.float32)
    try:
        with wave.open(str(audio_path), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
            sr = wf.getframerate() or 16000
    except Exception:
        return np.zeros(len(timestamps), dtype=np.float32)

    s = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if len(s) == 0:
        return np.zeros(len(timestamps), dtype=np.float32)

    half = int(0.08 * sr)
    vals = np.zeros(len(timestamps), dtype=np.float32)
    for idx, t in enumerate(timestamps):
        center = int(round(t * sr))
        a = max(0, center - half)
        b = min(len(s), center + half)
        if b > a:
            vals[idx] = float(np.sqrt(np.mean(s[a:b] ** 2) + 1e-9))

    p95 = float(np.percentile(vals, 95)) if np.max(vals) > 0 else 1.0
    noise = float(np.percentile(vals, 15))
    return np.clip((vals - noise) / max(p95 * 0.85, 1e-4), 0.0, 1.0).astype(np.float32)


class _TrackAccumulator:
    """Internal cross-frame face track accumulator."""
    def __init__(self, track_id: int, frame_idx: int, t: float, row: np.ndarray,
                 mouth_patch: Optional[np.ndarray], skin_patch: Optional[np.ndarray], mouth_dark: float):
        self.track_id = track_id
        self.obs: List[Dict[str, Any]] = []
        self.add(frame_idx, t, row, mouth_patch, skin_patch, mouth_dark)

    def add(self, frame_idx: int, t: float, row: np.ndarray,
            mouth_patch: Optional[np.ndarray], skin_patch: Optional[np.ndarray], mouth_dark: float):
        bbox = [float(row[0]), float(row[1]), float(row[2]), float(row[3])]
        conf = float(row[14]) if len(row) > 14 else 1.0
        self.obs.append({
            "frame_idx": frame_idx,
            "t": t,
            "bbox": bbox,
            "conf": conf,
            "mouth_patch": mouth_patch,
            "skin_patch": skin_patch,
            "mouth_dark": mouth_dark,
        })

    @property
    def last_bbox(self) -> List[float]:
        return self.obs[-1]["bbox"]

    @property
    def last_frame_idx(self) -> int:
        return int(self.obs[-1]["frame_idx"])


def _crop_mouth_and_skin(frame: np.ndarray, row: np.ndarray) -> Tuple[Optional[np.ndarray], Optional[np.ndarray], float]:
    """
    Extracts normalized grayscale 24x16 mouth ROI and 24x12 cheek/forehead ROI
    (used to cancel global exposure/camera shake) plus inner mouth darkness ratio.
    """
    h, w = frame.shape[:2]
    fx, fy, fw, fh = float(row[0]), float(row[1]), float(row[2]), float(row[3])
    rx_m, ry_m, lx_m, ly_m = float(row[10]), float(row[11]), float(row[12]), float(row[13])
    mcx = 0.5 * (rx_m + lx_m)
    mcy = 0.5 * (ry_m + ly_m)
    mw = max(10.0, float(np.hypot(lx_m - rx_m, ly_m - ry_m)))

    mx0 = max(0, int(mcx - mw * 0.42))
    mx1 = min(w, int(mcx + mw * 0.42))
    my0 = max(0, int(mcy - mw * 0.24))
    my1 = min(h, int(mcy + mw * 0.26))

    mouth_patch = None
    mouth_dark = 0.0
    if mx1 - mx0 >= 6 and my1 - my0 >= 4:
        gray_m = cv2.cvtColor(frame[my0:my1, mx0:mx1], cv2.COLOR_BGR2GRAY)
        mouth_patch = cv2.resize(gray_m, (24, 16), interpolation=cv2.INTER_AREA).astype(np.float32)
        mouth_patch = mouth_patch - np.mean(mouth_patch)
        edge_lum = max(35.0, float(np.percentile(gray_m, 85)))
        mouth_dark = float(np.mean(gray_m < edge_lum * 0.48))

    # Forehead / upper bridge reference ROI for motion subtraction
    sx0 = max(0, int(fx + fw * 0.28))
    sx1 = min(w, int(fx + fw * 0.72))
    sy0 = max(0, int(fy + fh * 0.14))
    sy1 = min(h, int(fy + fh * 0.30))
    skin_patch = None
    if sx1 - sx0 >= 6 and sy1 - sy0 >= 4:
        gray_s = cv2.cvtColor(frame[sy0:sy1, sx0:sx1], cv2.COLOR_BGR2GRAY)
        skin_patch = cv2.resize(gray_s, (24, 12), interpolation=cv2.INTER_AREA).astype(np.float32)
        skin_patch = skin_patch - np.mean(skin_patch)

    return mouth_patch, skin_patch, mouth_dark


class FaceVerifier:
    def __init__(self, model_path: Optional[Path] = None):
        self.model_path = model_path or YUNET_MODEL_PATH
        if not self.model_path.exists():
            raise FileNotFoundError(f"YuNet face model not found at {self.model_path}")

    def verify_video(
        self,
        video_path: Path,
        sample_fps: int = 3,
        audio_path: Optional[Path] = None,
        preview_out_path: Optional[Path] = None,
    ) -> FaceCheckResult:
        """
        Separates face detection, persistent face tracking, static background filtering,
        mouth-motion active-speaker analysis, and audio voice counting:
        - Repeated detections of the same person across frames merge into one track.
        - Static photos, wall posters, and tiny face-like regions are ignored as non-speaking objects.
        - Audio energy + distinct-voice estimation prevents visual detections alone from failing.
        - Multiple non-static people yield either auto-selection of the clear active speaker
          or a user-selectable `select_speaker` step with annotated candidate overlays.
        """
        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            return FaceCheckResult(
                is_valid=False,
                face_presence_ratio=0.0,
                max_simultaneous_faces=0,
                frames_inspected=0,
                error_code="VIDEO_OPEN_FAILED",
                verification_status="no_face_detected",
                message=f"Unable to open video stream at {video_path.name}."
            )

        video_fps = float(cap.get(cv2.CAP_PROP_FPS) or 24.0)
        if video_fps < 5.0 or video_fps > 120.0:
            video_fps = 24.0
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 640)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 480)
        frame_area = float(max(1, width * height))

        step = max(1, int(round(video_fps / sample_fps)))
        detector = cv2.FaceDetectorYN_create(
            str(self.model_path), "", (width, height),
            score_threshold=0.58, nms_threshold=0.3, top_k=5000
        )

        frames_inspected = 0
        any_face_frames = 0
        max_faces_seen = 0
        tracks: List[_TrackAccumulator] = []
        sampled_times: List[float] = []
        frame_track_map: Dict[int, List[int]] = {}  # sample_frame_idx -> [track_ids visible]

        frame_idx = 0
        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break

            if frame_idx % step == 0:
                frames_inspected += 1
                t = frame_idx / video_fps
                sampled_times.append(t)

                detector.setInputSize((frame.shape[1], frame.shape[0]))
                _, faces = detector.detect(frame)

                det_list = list(faces) if faces is not None else []
                max_faces_seen = max(max_faces_seen, len(det_list))
                if det_list:
                    any_face_frames += 1

                # Match detections greedily to active tracks
                used_tracks = set()
                visible_here = []
                # Sort detections largest area first so main people match cleanly before tiny posters
                det_list.sort(key=lambda r: float(r[2]) * float(r[3]), reverse=True)

                for row in det_list:
                    bbox = [float(row[0]), float(row[1]), float(row[2]), float(row[3])]
                    cx, cy = bbox[0] + 0.5 * bbox[2], bbox[1] + 0.5 * bbox[3]
                    area = bbox[2] * bbox[3]

                    best_tr = None
                    best_score = 0.0
                    for tr in tracks:
                        if tr.track_id in used_tracks:
                            continue
                        # Do not bridge across very long absence if distant
                        frame_gap = frames_inspected - tr.obs[-1].get("sample_k", frames_inspected)
                        if frame_gap > max(12, sample_fps * 4):
                            continue
                        lb = tr.last_bbox
                        lcx, lcy = lb[0] + 0.5 * lb[2], lb[1] + 0.5 * lb[3]
                        larea = lb[2] * lb[3]
                        size_ratio = min(area, larea) / max(area, larea, 1.0)
                        if size_ratio < 0.35:
                            continue
                        norm_dist = np.hypot(cx - lcx, cy - lcy) / max(lb[2], lb[3], bbox[2], bbox[3], 1.0)
                        iou = _bbox_iou(bbox, lb)
                        if iou >= 0.18 or norm_dist <= 0.75:
                            match_score = iou + max(0.0, 1.0 - norm_dist) * 0.6 + size_ratio * 0.3
                            if match_score > best_score:
                                best_score = match_score
                                best_tr = tr

                    mouth_p, skin_p, mouth_d = _crop_mouth_and_skin(frame, row)
                    if best_tr is not None:
                        best_tr.add(frame_idx, t, row, mouth_p, skin_p, mouth_d)
                        best_tr.obs[-1]["sample_k"] = frames_inspected
                        used_tracks.add(best_tr.track_id)
                        visible_here.append(best_tr.track_id)
                    else:
                        new_tr = _TrackAccumulator(len(tracks), frame_idx, t, row, mouth_p, skin_p, mouth_d)
                        new_tr.obs[-1]["sample_k"] = frames_inspected
                        tracks.append(new_tr)
                        used_tracks.add(new_tr.track_id)
                        visible_here.append(new_tr.track_id)

                frame_track_map[frame_idx] = visible_here

            frame_idx += 1

        cap.release()

        if frames_inspected == 0:
            return FaceCheckResult(
                is_valid=False,
                face_presence_ratio=0.0,
                max_simultaneous_faces=0,
                frames_inspected=0,
                error_code="EMPTY_VIDEO",
                verification_status="no_face_detected",
                message="Video contains no readable frames."
            )

        presence_overall = any_face_frames / frames_inspected
        if not tracks or presence_overall < MIN_FACE_PRESENCE_RATIO:
            return FaceCheckResult(
                is_valid=False,
                face_presence_ratio=round(presence_overall, 2),
                max_simultaneous_faces=max_faces_seen,
                frames_inspected=frames_inspected,
                error_code="NO_FACE_DETECTED",
                verification_status="no_face_detected",
                message=(
                    f"No clearly visible speaker face detected (face visible in only {presence_overall:.0%} "
                    f"of sampled frames; minimum required is {MIN_FACE_PRESENCE_RATIO:.0%})."
                ),
            )

        # Evaluate audio voice count and sampled audio speech envelope
        est_audio_voices, voice_diag = _estimate_audio_voice_count(audio_path)
        audio_env = _extract_audio_energy_at_times(audio_path, sampled_times)
        time_to_audio = {round(t, 4): float(e) for t, e in zip(sampled_times, audio_env)}

        # Compute per-track scores
        max_track_area = max(
            float(np.mean([o["bbox"][2] * o["bbox"][3] for o in tr.obs])) / frame_area
            for tr in tracks
        )

        evaluated: List[Dict[str, Any]] = []
        for tr in tracks:
            obs = tr.obs
            pres = len(obs) / frames_inspected
            mean_area = float(np.mean([o["bbox"][2] * o["bbox"][3] for o in obs])) / frame_area
            mean_w = float(np.mean([o["bbox"][2] for o in obs]))
            mean_conf = float(np.mean([o["conf"] for o in obs]))

            # Compute relative mouth motion (canceling skin/forehead global changes)
            mouth_deltas = []
            dark_vals = []
            pair_audio = []
            for k in range(1, len(obs)):
                prev_o, curr_o = obs[k - 1], obs[k]
                if curr_o["sample_k"] - prev_o["sample_k"] > 3:
                    continue
                mp0, mp1 = prev_o["mouth_patch"], curr_o["mouth_patch"]
                if mp0 is not None and mp1 is not None:
                    m_diff = float(np.mean(np.abs(mp1 - mp0))) / 255.0
                    sp0, sp1 = prev_o["skin_patch"], curr_o["skin_patch"]
                    s_diff = float(np.mean(np.abs(sp1 - sp0))) / 255.0 if (sp0 is not None and sp1 is not None) else 0.0
                    # Net localized mouth articulation above forehead change
                    net_m = max(0.0, m_diff - 0.55 * s_diff)
                    mouth_deltas.append(net_m)
                    dark_vals.append(abs(curr_o["mouth_dark"] - prev_o["mouth_dark"]))
                    pair_audio.append(time_to_audio.get(round(curr_o["t"], 4), 0.0))

            mouth_activity = (
                float(np.mean(mouth_deltas)) + 0.35 * float(np.mean(dark_vals))
                if mouth_deltas else 0.0
            )

            # Audio-visual correlation: does this track's mouth move more when audio speaks than when quiet?
            av_sync = 0.0
            if len(mouth_deltas) >= 6 and np.max(pair_audio) > 0.2:
                pa = np.array(pair_audio, dtype=np.float32)
                md = np.array(mouth_deltas, dtype=np.float32)
                speech_on = pa >= 0.25
                speech_off = pa < 0.15
                if np.any(speech_on) and np.any(speech_off):
                    av_sync = max(0.0, float(np.mean(md[speech_on]) - np.mean(md[speech_off])))
                elif np.std(pa) > 1e-4 and np.std(md) > 1e-4:
                    corr = float(np.corrcoef(pa, md)[0, 1])
                    av_sync = max(0.0, corr * 0.08)

            # Median representative bounding box from high-confidence middle observations
            sorted_obs = sorted(obs, key=lambda o: o["conf"], reverse=True)
            rep_bbox = [int(round(v)) for v in sorted_obs[0]["bbox"]]

            # Classify static background posters / wall pictures / spurious mini-blobs:
            # Tiny relative area (<18% of largest foreground face AND small pixel width)
            # OR brief sporadic false detections (<12% presence when another track is strong)
            tiny_relative = (mean_area < max_track_area * 0.20) and (mean_w < 75 or mean_area < 0.015)
            sporadic_ghost = pres < 0.15 and max_track_area > mean_area * 2.5
            static_wall_face = (mouth_activity < 0.012 and av_sync < 0.005 and mean_area < max_track_area * 0.45)
            is_static = bool(tiny_relative or sporadic_ghost or static_wall_face)

            evaluated.append({
                "track": tr,
                "pres": pres,
                "mean_area": mean_area,
                "mean_conf": mean_conf,
                "mouth_activity": mouth_activity,
                "av_sync": av_sync,
                "rep_bbox": rep_bbox,
                "is_static": is_static,
            })

        # Ensure at least the most prominent track remains as a person candidate if everything got marked static
        person_evals = [e for e in evaluated if not e["is_static"]]
        if not person_evals:
            best_fallback = max(evaluated, key=lambda e: e["pres"] * 0.6 + (e["mean_area"] / max(max_track_area, 1e-6)) * 0.4)
            best_fallback["is_static"] = False
            person_evals = [best_fallback]

        static_ignored = len(evaluated) - len(person_evals)

        # Normalize features across person candidates for ranking
        max_mouth = max((e["mouth_activity"] for e in person_evals), default=1e-4) or 1e-4
        max_av = max((e["av_sync"] for e in person_evals), default=1e-4) or 1e-4
        max_p_area = max((e["mean_area"] for e in person_evals), default=1e-4) or 1e-4

        candidates: List[FaceTrackCandidate] = []
        for idx, e in enumerate(sorted(person_evals, key=lambda x: (x["pres"] * 0.4 + x["mean_area"] / max_p_area * 0.3 + x["mouth_activity"] / max_mouth * 0.3), reverse=True)):
            tr = e["track"]
            mouth_norm = e["mouth_activity"] / max_mouth
            av_norm = e["av_sync"] / max_av
            area_norm = e["mean_area"] / max_p_area
            sp_score = round(0.42 * mouth_norm + 0.25 * av_norm + 0.20 * e["pres"] + 0.13 * area_norm, 3)
            e["speaker_score"] = sp_score

            bx, by, bw, bh = e["rep_bbox"]
            norm_bbox = [
                round(max(0.0, bx / width), 4),
                round(max(0.0, by / height), 4),
                round(min(1.0, bw / width), 4),
                round(min(1.0, bh / height), 4),
            ]
            candidates.append(FaceTrackCandidate(
                track_id=tr.track_id,
                bbox=e["rep_bbox"],
                norm_bbox=norm_bbox,
                frame_width=width,
                frame_height=height,
                presence_ratio=round(e["pres"], 2),
                mean_area_ratio=round(e["mean_area"], 4),
                mean_confidence=round(e["mean_conf"], 2),
                mouth_motion_score=round(e["mouth_activity"], 4),
                av_sync_score=round(e["av_sync"], 4),
                speaker_score=sp_score,
                is_likely_static=False,
                classification="person",
                label=f"Person {idx + 1}",
            ))

        # Sort candidates by speaker likelihood descending
        candidates.sort(key=lambda c: c.speaker_score, reverse=True)
        for i, c in enumerate(candidates):
            c.label = f"Person {i + 1}"

        # Filter weak background tracks that barely appeared alongside a strong main person
        dominant = candidates[0]
        significant_people = [
            c for c in candidates
            if c.presence_ratio >= 0.20 or c.track_id == dominant.track_id
        ]

        # Helper to render an annotated preview frame when multiple person candidates exist
        preview_ts = 0.0
        if preview_out_path and (len(significant_people) >= 2):
            sig_ids = {c.track_id for c in significant_people}
            best_fidx = dominant.track_id
            best_vis_count = -1
            best_f_actual = 0
            for f_actual, vis_ids in frame_track_map.items():
                overlap_cnt = len(sig_ids.intersection(vis_ids))
                if overlap_cnt > best_vis_count:
                    best_vis_count = overlap_cnt
                    best_f_actual = f_actual

            cap_prev = cv2.VideoCapture(str(video_path))
            cap_prev.set(cv2.CAP_PROP_POS_FRAMES, int(best_f_actual))
            ok, prev_frame = cap_prev.read()
            cap_prev.release()
            if ok:
                preview_ts = round(best_f_actual / video_fps, 2)
                # Update normalized boxes to match exact preview frame positions so UI markers align cleanly
                ev_by_id = {e["track"].track_id: e["track"] for e in evaluated}
                for cand in significant_people:
                    tr_obj = ev_by_id.get(cand.track_id)
                    if tr_obj:
                        exact_obs = min(tr_obj.obs, key=lambda o: abs(o["frame_idx"] - best_f_actual))
                        bx, by, bw, bh = [int(round(v)) for v in exact_obs["bbox"]]
                        cand.bbox = [bx, by, bw, bh]
                        cand.norm_bbox = [
                            round(max(0.0, bx / width), 4),
                            round(max(0.0, by / height), 4),
                            round(min(1.0, bw / width), 4),
                            round(min(1.0, bh / height), 4),
                        ]
                cv2.imwrite(str(preview_out_path), prev_frame)

        # Decision Branch 1: Only ONE real person track (after filtering wall posters/photos)
        if len(significant_people) == 1:
            speaker = significant_people[0]
            speaker.classification = "active_speaker"
            ignored_note = (
                f" Filtered {static_ignored} static background face-like object(s)/poster(s)."
                if static_ignored > 0 else ""
            )
            voice_note = (
                " Note: Audio suggests more than one voice may be audible, though only one person is visible."
                if est_audio_voices >= 2 else ""
            )
            return FaceCheckResult(
                is_valid=True,
                face_presence_ratio=speaker.presence_ratio,
                max_simultaneous_faces=len(significant_people),
                frames_inspected=frames_inspected,
                error_code=None,
                verification_status="single_speaker_verified",
                selection_required=False,
                multiple_active_speakers_warning=False,
                detected_face_tracks=len(tracks),
                active_speaker_tracks=1,
                static_objects_ignored=static_ignored,
                estimated_audio_voices=est_audio_voices,
                selected_track_id=speaker.track_id,
                sample_bbox=speaker.bbox,
                face_candidates=significant_people,
                message=(
                    f"Single speaking person verified ({speaker.presence_ratio:.0%} visibility across "
                    f"{frames_inspected} sampled frames; audio voices detected: {est_audio_voices})."
                    f"{ignored_note}{voice_note}"
                ),
            )

        # Decision Branch 2: Multiple people tracked -> inspect whether ONE speaker clearly leads
        top = significant_people[0]
        second = significant_people[1]

        # Require measurable spoken audio before auto-selecting one person among 2+ visible people,
        # and avoid auto-selecting if a second visible person is also moving their mouth substantially.
        has_speech_audio = bool(voice_diag.get("voiced_chunks", 0) >= 4)
        clear_single_speaker = (
            has_speech_audio
            and est_audio_voices == 1
            and top.presence_ratio >= 0.45
            and top.mouth_motion_score >= 0.020
            and (
                second.mouth_motion_score < 0.020
                or top.mouth_motion_score >= second.mouth_motion_score * 2.2
                or (top.speaker_score - second.speaker_score) >= 0.28
            )
        )

        if clear_single_speaker:
            top.classification = "active_speaker"
            for other in significant_people[1:]:
                other.classification = "person_silent"
            return FaceCheckResult(
                is_valid=True,
                face_presence_ratio=top.presence_ratio,
                max_simultaneous_faces=len(significant_people),
                frames_inspected=frames_inspected,
                error_code=None,
                verification_status="auto_selected_speaker",
                selection_required=False,
                multiple_active_speakers_warning=False,
                detected_face_tracks=len(tracks),
                active_speaker_tracks=1,
                static_objects_ignored=static_ignored,
                estimated_audio_voices=est_audio_voices,
                selected_track_id=top.track_id,
                sample_bbox=top.bbox,
                face_candidates=significant_people,
                preview_frame_timestamp=preview_ts,
                message=(
                    f"Automatically identified {top.label} as the active speaker among "
                    f"{len(significant_people)} visible people (audio voices detected: 1; "
                    f"ignored {static_ignored} static background region(s))."
                ),
            )

        # Decision Branch 3: Audio AND Video show multiple active speakers
        both_talking = (
            est_audio_voices >= 2
            and top.mouth_motion_score >= 0.025
            and second.mouth_motion_score >= 0.025
        )
        if both_talking:
            for c in significant_people:
                if c.mouth_motion_score >= 0.025:
                    c.classification = "active_speaker"
            active_cnt = sum(1 for c in significant_people if c.classification == "active_speaker")
            return FaceCheckResult(
                is_valid=False,
                face_presence_ratio=round(presence_overall, 2),
                max_simultaneous_faces=len(significant_people),
                frames_inspected=frames_inspected,
                error_code="MULTIPLE_ACTIVE_SPEAKERS",
                verification_status="multiple_active_speakers_warning",
                selection_required=True,
                multiple_active_speakers_warning=True,
                detected_face_tracks=len(tracks),
                active_speaker_tracks=active_cnt,
                static_objects_ignored=static_ignored,
                estimated_audio_voices=est_audio_voices,
                selected_track_id=None,
                sample_bbox=top.bbox,
                face_candidates=significant_people,
                preview_frame_timestamp=preview_ts,
                message=(
                    f"Multiple active speakers detected (audio indicates ~{est_audio_voices} distinct voices "
                    f"and {active_cnt} people show mouth movement). Multi-speaker dubbing cannot dub every "
                    "voice separately yet — select the speaker you want to dub below to continue."
                ),
            )

        # Decision Branch 4: Multiple people visible, active speaker uncertain -> Select Person UI
        return FaceCheckResult(
            is_valid=False,
            face_presence_ratio=round(presence_overall, 2),
            max_simultaneous_faces=len(significant_people),
            frames_inspected=frames_inspected,
            error_code="SELECT_SPEAKER_REQUIRED",
            verification_status="select_speaker",
            selection_required=True,
            multiple_active_speakers_warning=False,
            detected_face_tracks=len(tracks),
            active_speaker_tracks=len(significant_people),
            static_objects_ignored=static_ignored,
            estimated_audio_voices=est_audio_voices,
            selected_track_id=None,
            sample_bbox=top.bbox,
            face_candidates=significant_people,
            preview_frame_timestamp=preview_ts,
            message=(
                f"{len(significant_people)} people detected in the video, and the active speaker could not be "
                "determined automatically with high confidence. Select the person speaking to continue."
            ),
        )
