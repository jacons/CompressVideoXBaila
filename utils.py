import subprocess
from pathlib import Path

ffmpeg_path = "./ffmpeg"

# Compressione finale, applicata da concat_video (l'ultima passata sul file).
ENCODE_ARGS = [
    "-movflags", "+faststart",  # Flag per lo streaming web
    "-c:v", "libx265",
    "-preset", "slow",  # Preset slow per massima compressione
    "-crf", "22",  # Alza a 24/26 se vuoi file più piccoli, a costo di qualità.
    # Niente -maxrate/-bufsize: il filtro concat esce con un framerate fasullo
    # (tbn 1000k), x265 ci calcola sopra il budget VBV e strozzava il bitrate a
    # ~300 kb/s indipendentemente dal CRF. Senza VBV il CRF torna a comandare.
    "-pix_fmt", "yuv420p",
    "-tag:v", "hvc1",
    "-c:a", "aac",
    "-b:a", "128k",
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
    if watermark_path is None:
        # Nessun logo: solo scale, stesse impostazioni di encoding
        input_args = ["-i", video_path.as_posix()]
        filter_args = ["-vf", "scale=720:1280"]
    else:
        filter_str = (
            "[0:v]scale=720:1280[vid];"
            "[1:v]scale=134:-1[wm];"
            "[vid][wm]overlay=main_w-overlay_w-20:main_h-overlay_h-20"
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
        *ENCODE_ARGS,
        output_path.as_posix()
    ]

    try:
        subprocess.run(command, check=True, capture_output=True)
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
        subprocess.run(command, check=True, capture_output=True)
        return True
    except subprocess.CalledProcessError as e:
        print(f"Errore FFmpeg (Status {e.returncode}):")
        print(e.stderr)
        return False
