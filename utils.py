import json
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path

ffmpeg_path = "./ffmpeg"
ffprobe_path = "ffprobe"
TARGET_SIZE_RATIO = 0.95

# Compressione finale, applicata da concat_video (l'ultima passata sul file).
ENCODE_ARGS = [
    "-movflags", "+faststart",  # Flag per lo streaming web
    "-c:v", "libx265",
    "-preset", "slow",  # Preset slow per massima compressione
    "-pix_fmt", "yuv420p",
    "-tag:v", "hvc1",
    "-c:a", "aac",
]

# Passata intermedia (process_video -> media/temp.mp4): serve solo come input al
# concat, quindi quasi lossless. Comprimere qui *e* nel concat significherebbe
# due passate lossy in fila e la qualità si sfalda.
INTERMEDIATE_ARGS = [
    "-c:v", "libx264",
    "-preset", "veryfast",
    "-crf", "16",
    "-pix_fmt", "yuv420p",
    "-c:a", "aac",
    "-b:a", "192k",
]


def probe_media(path: Path) -> dict:
    result = subprocess.run(
        [ffprobe_path, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        check=True, capture_output=True, text=True,
    )
    return json.loads(result.stdout)


def output_dimensions(width: int, height: int) -> tuple[int, int]:
    scale = min(1, 720 / width, 1280 / height)
    return max(2, int(width * scale) // 2 * 2), max(2, int(height * scale) // 2 * 2)


def make_intro(output_path: Path, watermark_path: Path | None = None, bg_color: str = "white") -> bool:
    silent_audio = "anullsrc=channel_layout=stereo:sample_rate=44100[aud_null]"

    if watermark_path is None:
        # Intro senza logo: solo la card bianca, video preso direttamente dall'input
        wm_args = []
        filter_str = silent_audio
        video_map = "0:v"
    else:
        filter_str = (
            # 1. Genera l'audio silenzioso
            f"{silent_audio};"
            # 2. Gestione Watermark (Fade-in immediato)
            "[1:v]scale=720*0.3:-1,format=rgba,colorchannelmixer=aa=0[wm_invisible];"
            "[1:v]scale=720*0.3:-1,format=rgba[wm_visible];"
            # L'espressione ora interpola tra A e B da T=0 a T=1
            "[wm_invisible][wm_visible]blend=all_expr='A+(B-A)*clip(T,0,1)':shortest=1[wm];"
            # 3. Overlay centrato
            "[0:v][wm]overlay=(main_w-overlay_w)/2:(main_h-overlay_h)/2:format=auto[vid]"
        )
        wm_args = ["-loop", "1", "-i", watermark_path.as_posix()]
        video_map = "[vid]"

    command = [
        ffmpeg_path,
        "-y",
        "-f", "lavfi", "-i", f"color=c={bg_color}:s=720x1280:d=1",
        *wm_args,
        "-filter_complex", filter_str,
        "-map", video_map,
        "-map", "[aud_null]",
        "-c:v", "libx264",
        "-c:a", "aac",
        "-b:a", "128k",
        "-pix_fmt", "yuv420p",
        "-t", "1",
        output_path.as_posix()
    ]
    try:
        subprocess.run(command, check=True)
        return True
    except subprocess.CalledProcessError as e:
        print(f"Errore FFmpeg (Status {e.returncode}):")
        print(e.stderr)
        return False


def process_video(video_path: Path, output_file: Path, watermark_path: Path | None = None) -> bool:
    try:
        video = next(s for s in probe_media(video_path)["streams"] if s["codec_type"] == "video")
        width, height = video["width"], video["height"]
        sar = Fraction(video.get("sample_aspect_ratio", "1:1").replace(":", "/"))
        rotation = next((s["rotation"] for s in video.get("side_data_list", []) if "rotation" in s), 0)
        # FFmpeg autorotates before filtering; normalize non-square pixels by shrinking.
        if abs(rotation) % 180 == 90:
            width, height, sar = height, width, 1 / sar
        width, height = output_dimensions(width * min(1, sar), height / max(1, sar))
    except (OSError, ValueError, KeyError, StopIteration, ZeroDivisionError, subprocess.CalledProcessError) as e:
        print(f"Cannot inspect source video: {e}")
        return False
    scale_filter = f"scale={width}:{height},setsar=1"
    if watermark_path is None:
        # Nessun logo: solo scale, stesse impostazioni di encoding
        input_args = ["-i", video_path.as_posix()]
        filter_args = ["-vf", scale_filter]
    else:
        filter_str = (
            f"[0:v]{scale_filter}[vid];"
            f"[1:v]scale={max(2, round(134 * width / 720))}:-1[wm];"
            f"[vid][wm]overlay=main_w-overlay_w-{round(20 * width / 720)}:"
            f"main_h-overlay_h-{round(20 * width / 720)}"
        )
        input_args = ["-i", video_path.as_posix(), "-i", watermark_path.as_posix()]
        filter_args = ["-filter_complex", filter_str]

    command = [
        ffmpeg_path,
        "-y",
        *input_args,
        *filter_args,
        "-map_metadata", "0",
        *INTERMEDIATE_ARGS,
        output_file.as_posix()
    ]
    try:
        subprocess.run(command, check=True, capture_output=True)
        return True
    except subprocess.CalledProcessError as e:
        print(f"Errore FFmpeg (Status {e.returncode}):")
        print(e.stderr)
        return False


def concat_video(intro_path: Path, video_path: Path, output_path: Path, *, source_path: Path) -> bool:
    """Publish only an output below 95% of the original source size."""
    try:
        if output_path.resolve() in {p.resolve() for p in (source_path, intro_path, video_path)}:
            raise ValueError("Output must be different from all inputs")
        source = probe_media(source_path)
        clip = probe_media(video_path)
        intro = probe_media(intro_path)
        video = next(s for s in clip["streams"] if s["codec_type"] == "video")
        fps = Fraction(video["avg_frame_rate"])  # r_frame_rate can be 120 on 30 fps phone videos
        if fps <= 0:
            raise ValueError("Invalid source frame rate")
        width, height = video["width"], video["height"]
        duration = float(clip["format"]["duration"]) + 2 * float(intro["format"]["duration"])
        target_bytes = int(source_path.stat().st_size * TARGET_SIZE_RATIO)
        audio = next((s for s in source["streams"] if s["codec_type"] == "audio"), {})
        audio_bitrate = min(128_000, int(audio.get("bit_rate", 128_000)))
        # Reserve 3% for the MP4 container and rate-control variation.
        video_bitrate = int(target_bytes * 0.97 * 8 / duration - audio_bitrate)
        filter_str = (
            f"[0:v]scale={width}:{height},setsar=1,fps={fps},format=yuv420p,"
            "setpts=PTS-STARTPTS,split=2[head][tail];"
            f"[1:v]setsar=1,fps={fps},format=yuv420p,setpts=PTS-STARTPTS[clip];"
            "[head][0:a][clip][1:a][tail][0:a]concat=n=3:v=1:a=1[v][a]"
        )
        command = [ffmpeg_path, "-y", "-i", str(intro_path), "-i", str(video_path),
                   "-filter_complex", filter_str, "-map", "[v]", "-map", "[a]",
                   *ENCODE_ARGS, "-b:a", str(audio_bitrate), "-r", str(fps), "-fps_mode", "cfr"]
        # Encode beside the destination so replace is atomic and failures keep the old file.
        with tempfile.TemporaryDirectory(prefix=".encode-", dir=output_path.parent) as folder:
            candidate = Path(folder) / "output.mp4"
            subprocess.run([*command, "-crf", "22", str(candidate)], check=True, capture_output=True)
            if candidate.stat().st_size > target_bytes:
                if video_bitrate < 32_000:
                    raise ValueError("Source is too small for the cards and audio budget")
                print(f"CRF output exceeds budget; two-pass video bitrate: {video_bitrate / 1000:.0f} kb/s")
                stats = Path(folder) / "x265.log"
                for pass_number in (1, 2):
                    pass_args = ["-b:v", str(video_bitrate), "-x265-params",
                                 f"pass={pass_number}:stats={stats}"]
                    destination = ["-f", "null", "-"] if pass_number == 1 else [str(candidate)]
                    subprocess.run([*command, *pass_args, *destination], check=True, capture_output=True)
            if not 0 < candidate.stat().st_size <= target_bytes:
                raise ValueError("Encoding exceeded the size budget; existing output preserved")
            candidate.replace(output_path)
        print(f"Saved {output_path}: {output_path.stat().st_size / source_path.stat().st_size:.1%} of original size")
        return True
    except (OSError, ValueError, KeyError, StopIteration, ZeroDivisionError, subprocess.CalledProcessError) as e:
        print(f"Compression failed: {e}")
        if isinstance(e, subprocess.CalledProcessError):
            print(e.stderr)
        return False
