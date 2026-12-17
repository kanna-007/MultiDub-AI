"""
Sample Video Generator for Testing
Generates royalty-free test clips specifically designed for testing:
1. sample_en_speaker.mp4: Single visible speaker with English voice & subtle background tone.
2. sample_es_speaker.mp4: Single visible speaker with Spanish voice (verifies non-English detection).
3. sample_noface.mp4: Video without face (verifies NO_FACE_DETECTED rejection).
4. sample_multiface.mp4: Video with multiple faces (verifies MULTIPLE_SPEAKERS_DETECTED rejection).
"""
import asyncio
import cv2
import numpy as np
import subprocess
from pathlib import Path
import edge_tts

SAMPLES_DIR = Path(__file__).resolve().parent

def draw_speaker_face(
    frame: np.ndarray,
    center_x: int,
    center_y: int,
    scale: float = 1.0,
    mouth_open: float = 0.0,
    blink: bool = False
):
    """
    Renders a realistic stylized portrait face with eyes, eyebrows, nose, mouth,
    and hair that YuNet face detector cleanly identifies as a clear human face.
    """
    # Skin tone
    skin_color = (195, 215, 240)  # BGR warm beige
    shadow_color = (165, 185, 215)
    hair_color = (30, 45, 60)      # Dark brown
    lip_color = (140, 150, 205)    # Natural rose

    r_w = int(75 * scale)
    r_h = int(105 * scale)

    # Neck
    cv2.rectangle(frame, (center_x - int(25*scale), center_y + int(70*scale)),
                  (center_x + int(25*scale), center_y + int(140*scale)), shadow_color, -1)
    
    # Head / Face oval
    cv2.ellipse(frame, (center_x, center_y), (r_w, r_h), 0, 0, 360, skin_color, -1)
    cv2.ellipse(frame, (center_x, center_y), (r_w, r_h), 0, 0, 360, (140, 160, 190), 2)

    # Hair top
    cv2.ellipse(frame, (center_x, center_y - int(55*scale)), (int(r_w * 1.08), int(r_h * 0.65)), 0, 180, 360, hair_color, -1)
    cv2.circle(frame, (center_x - int(70*scale), center_y - int(30*scale)), int(22*scale), hair_color, -1)
    cv2.circle(frame, (center_x + int(70*scale), center_y - int(30*scale)), int(22*scale), hair_color, -1)

    # Eyes
    eye_y = center_y - int(10 * scale)
    eye_dx = int(30 * scale)
    if not blink:
        # Left eye
        cv2.ellipse(frame, (center_x - eye_dx, eye_y), (int(14*scale), int(8*scale)), 0, 0, 360, (255, 255, 255), -1)
        cv2.circle(frame, (center_x - eye_dx, eye_y), int(5*scale), (70, 50, 40), -1)
        cv2.circle(frame, (center_x - eye_dx - int(2*scale), eye_y - int(2*scale)), int(2*scale), (255, 255, 255), -1)
        # Right eye
        cv2.ellipse(frame, (center_x + eye_dx, eye_y), (int(14*scale), int(8*scale)), 0, 0, 360, (255, 255, 255), -1)
        cv2.circle(frame, (center_x + eye_dx, eye_y), int(5*scale), (70, 50, 40), -1)
        cv2.circle(frame, (center_x + eye_dx - int(2*scale), eye_y - int(2*scale)), int(2*scale), (255, 255, 255), -1)
    else:
        # Blinking eye curves
        cv2.ellipse(frame, (center_x - eye_dx, eye_y), (int(12*scale), int(4*scale)), 0, 0, 180, (40, 40, 40), 2)
        cv2.ellipse(frame, (center_x + eye_dx, eye_y), (int(12*scale), int(4*scale)), 0, 0, 180, (40, 40, 40), 2)

    # Eyebrows
    cv2.ellipse(frame, (center_x - eye_dx, eye_y - int(16*scale)), (int(16*scale), int(4*scale)), 0, 180, 360, (50, 60, 75), 2)
    cv2.ellipse(frame, (center_x + eye_dx, eye_y - int(16*scale)), (int(16*scale), int(4*scale)), 0, 180, 360, (50, 60, 75), 2)

    # Nose
    nose_y = center_y + int(20 * scale)
    cv2.ellipse(frame, (center_x, nose_y), (int(7*scale), int(14*scale)), 0, 0, 180, (150, 170, 200), 2)

    # Mouth
    mouth_y = center_y + int(55 * scale)
    mouth_w = int(24 * scale)
    mouth_h = int((8 + 16 * mouth_open) * scale)
    
    # Outer lips
    cv2.ellipse(frame, (center_x, mouth_y), (mouth_w, mouth_h), 0, 0, 360, lip_color, -1)
    if mouth_open > 0.2:
        # Inner oral cavity
        cv2.ellipse(frame, (center_x, mouth_y), (int(mouth_w * 0.75), int(mouth_h * 0.6)), 0, 0, 360, (50, 40, 60), -1)
        # Subtle teeth
        cv2.rectangle(frame, (center_x - int(8*scale), mouth_y - int(mouth_h*0.35)),
                      (center_x + int(8*scale), mouth_y), (240, 245, 250), -1)

async def generate_speech_audio(text: str, voice: str, out_wav: Path):
    temp_mp3 = out_wav.with_suffix(".mp3")
    comm = edge_tts.Communicate(text, voice)
    await comm.save(str(temp_mp3))
    
    # Add subtle background tone (-28dB sine/pad) to verify background preservation
    filter_expr = (
        "sine=f=220:r=44100:d=15,volume=-32dB[ambient];"
        "[0:a][ambient]amix=inputs=2:duration=first"
    )
    cmd = [
        "ffmpeg", "-y", "-i", str(temp_mp3),
        "-filter_complex", filter_expr,
        "-ac", "1", "-ar", "16000",
        str(out_wav)
    ]
    subprocess.run(cmd, capture_output=True, check=True)
    if temp_mp3.exists():
        temp_mp3.unlink()

def create_video_with_face(
    audio_wav: Path,
    output_mp4: Path,
    num_faces: int = 1,
    duration: float = 7.0
):
    width, height = 640, 480
    fps = 24.0
    total_frames = int(duration * fps)

    ffmpeg_cmd = [
        "ffmpeg", "-y",
        "-loglevel", "error",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-s", f"{width}x{height}",
        "-pix_fmt", "bgr24",
        "-r", str(fps),
        "-i", "-",
        "-i", str(audio_wav),
        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-crf", "22",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-shortest",
        str(output_mp4)
    ]
    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    for i in range(total_frames):
        # Studio background gradient
        frame = np.zeros((height, width, 3), dtype=np.uint8)
        # Vertical gradient
        for y in range(height):
            c_val = int(45 + (y / height) * 35)
            frame[y, :] = (c_val + 10, c_val, c_val - 5)

        t = i / fps
        # Natural mouth cadence
        mouth_open = max(0.0, np.sin(t * 7.5) * 0.75 + np.sin(t * 14.0) * 0.25)
        # Occasional blink
        blink = (int(t * 2) % 6 == 0 and (i % 6 < 2))

        if num_faces == 0:
            # Scenery / no face: draw landscape mountains and sun
            cv2.circle(frame, (120, 100), 45, (80, 220, 240), -1)
            pts = np.array([[50, 400], [240, 180], [400, 400]], np.int32)
            cv2.fillPoly(frame, [pts], (90, 110, 70))
            pts2 = np.array([[280, 400], [450, 220], [600, 400]], np.int32)
            cv2.fillPoly(frame, [pts2], (70, 95, 60))
            cv2.putText(frame, "Landscape Test (No Speaker)", (140, 440),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
        elif num_faces == 1:
            # Single speaker centered
            draw_speaker_face(frame, center_x=320, center_y=220, scale=1.35, mouth_open=mouth_open, blink=blink)
        elif num_faces == 2:
            # Two speakers side-by-side
            draw_speaker_face(frame, center_x=190, center_y=220, scale=1.1, mouth_open=mouth_open, blink=blink)
            draw_speaker_face(frame, center_x=450, center_y=220, scale=1.1, mouth_open=max(0.0, -mouth_open), blink=blink)

        try:
            proc.stdin.write(frame.tobytes())
        except BrokenPipeError:
            break

    try:
        proc.stdin.close()
    except Exception:
        pass
    proc.wait()
    import time
    time.sleep(0.2)

def safe_unlink(path: Path):
    try:
        path.unlink(missing_ok=True)
    except Exception:
        pass

async def main():
    print("Generating sample test clips for project...")
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)

    # 1. English speaker demo
    en_wav = SAMPLES_DIR / "temp_en.wav"
    en_text = "Welcome to our product demonstration. Multilingual dubbing allows you to reach global audiences seamlessly."
    await generate_speech_audio(en_text, "en-US-GuyNeural", en_wav)
    create_video_with_face(en_wav, SAMPLES_DIR / "sample_en_speaker.mp4", num_faces=1, duration=8.0)
    safe_unlink(en_wav)
    print("✓ Created sample_en_speaker.mp4")

    # 2. Spanish speaker demo (tests non-English detection)
    es_wav = SAMPLES_DIR / "temp_es.wav"
    es_text = "Bienvenidos a nuestra demostración de producto. El doblaje multilingüe le permite llegar a audiencias globales fácilmente."
    await generate_speech_audio(es_text, "es-ES-AlvaroNeural", es_wav)
    create_video_with_face(es_wav, SAMPLES_DIR / "sample_es_speaker.mp4", num_faces=1, duration=8.5)
    safe_unlink(es_wav)
    print("✓ Created sample_es_speaker.mp4")

    # 3. Negative test: No face
    silent_wav = SAMPLES_DIR / "temp_silent.wav"
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "5", str(silent_wav)], capture_output=True, check=True)
    create_video_with_face(silent_wav, SAMPLES_DIR / "sample_noface.mp4", num_faces=0, duration=5.0)
    print("✓ Created sample_noface.mp4 (negative test: no face)")

    # 4. Negative test: Multiple faces
    create_video_with_face(silent_wav, SAMPLES_DIR / "sample_multiface.mp4", num_faces=2, duration=5.0)
    safe_unlink(silent_wav)
    print("✓ Created sample_multiface.mp4 (negative test: multiple speakers)")

    print("All sample test clips generated successfully!")

if __name__ == "__main__":
    asyncio.run(main())
