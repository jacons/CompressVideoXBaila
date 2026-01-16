import subprocess
from pathlib import Path

ffmpeg_path = "./ffmpeg"

def make_intro(watermark_path:Path, output_path:Path)->bool:
    filter_str = (
        # 1. Genera l'audio silenzioso
        "anullsrc=channel_layout=stereo:sample_rate=44100[aud_null];"
        # 2. Gestione Watermark (Fade-in immediato)
        "[1:v]scale=1080*0.3:-1,format=rgba,colorchannelmixer=aa=0[wm_invisible];"
        "[1:v]scale=1080*0.3:-1,format=rgba[wm_visible];"
        # L'espressione ora interpola tra A e B da T=0 a T=1
        "[wm_invisible][wm_visible]blend=all_expr='A+(B-A)*clip(T,0,1)':shortest=1[wm];"
        # 3. Overlay centrato
        "[0:v][wm]overlay=(main_w-overlay_w)/2:(main_h-overlay_h)/2:format=auto[vid]"
    )
    command = [
        ffmpeg_path,
        "-y",
        "-f", "lavfi", "-i", "color=c=white:s=1080x1920:d=1",  # Durata allineata a -t
        "-loop", "1", "-i", watermark_path.as_posix(),
        "-filter_complex", filter_str,
        "-map", "[vid]",
        "-map", "[aud_null]",
        "-c:v", "libx264",
        "-c:a", "aac",
        "-b:a", "128k",
        "-pix_fmt", "yuv420p",
        "-t", "1",
        "-y",
        output_path.as_posix()
    ]
    try:
        subprocess.run(command, check=True, capture_output=True, text=True)
        return True
    except subprocess.CalledProcessError as e:
        print(f"Errore FFmpeg (Status {e.returncode}):")
        print(e.stderr)
        return False


def process_video(watermark_path:Path, video_path:Path, output_file:Path)->bool:

    filter_str = (
        "[0:v]scale=1080:1920[vid];"
        "[1:v]scale=200:-1[wm];"
        "[vid][wm]overlay=main_w-overlay_w-20:main_h-overlay_h-20"
    )
    command = [
        ffmpeg_path,
        "-y",
        "-i", video_path.as_posix(),
        "-i", watermark_path.as_posix(),
        "-filter_complex", filter_str,
        "-map_metadata", "0",
        "-map_metadata:s:v", "0:s:v",
        "-map_metadata:s:a", "0:s:a",
        "-movflags", "use_metadata_tags",
        "-c:v", "libx265",
        "-preset", "ultrafast",
        "-x265-params", '"pools=*"',
        "-threads", "0",
        "-b:v", "5M",
        "-maxrate", "8M",
        "-bufsize", "10M",
        "-pix_fmt", "yuv420p",
        "-tag:v", "hvc1",
        "-c:a", "aac",
        "-b:a", "128k",
        output_file.as_posix()
    ]
    try:
        subprocess.run(command, check=True, capture_output=True, text=True)
        return True
    except subprocess.CalledProcessError as e:
        print(f"Errore FFmpeg (Status {e.returncode}):")
        print(e.stderr)
        return False


def concat_video(intro_path:Path, video_path:Path, output_path:Path)->bool:
    filter_str  = "[0:v][0:a][1:v][1:a][0:v][0:a] concat=n=3:v=1:a=1 [v][a]"
    command = [
        ffmpeg_path,
        "-y",
        "-i", intro_path.as_posix(),
        "-i", video_path.as_posix(),
        "-filter_complex", filter_str,
        "-map", "[v]",
        "-map", "[a]",
        output_path.as_posix()
    ]

    try:
        subprocess.run(command, check=True, capture_output=True, text=True)
        return True
    except subprocess.CalledProcessError as e:
        print(f"Errore FFmpeg (Status {e.returncode}):")
        print(e.stderr)
        return False

def get_thumbnail(video_path:Path, thumbnail_path:Path )->bool:
    command = [
        ffmpeg_path,
        "-ss", "00:00:05",
        "-i", video_path.as_posix(),
        "-frames:v", "1",
        "-q:v", "2",
        thumbnail_path.as_posix()
    ]
    try:
        subprocess.run(command, check=True, capture_output=True, text=True)
        return True
    except subprocess.CalledProcessError as e:
        print(f"Errore FFmpeg (Status {e.returncode}):")
        print(e.stderr)
        return False
