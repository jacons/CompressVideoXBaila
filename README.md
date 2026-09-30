# CompressVideoXBaila

A small, FFmpeg-powered batch pipeline to **brand, compress and prepare vertical (9:16) dance videos** for social platforms such as Instagram Reels, TikTok and YouTube Shorts.

For every source clip the pipeline:

1. **Watermarks** the video (logo placed in the bottom-right corner).
2. **Compresses** it to a web-friendly H.265 / 720×1280 file with a controlled bitrate.
3. **Prepends a branded intro** (a 1-second white card with a fade-in watermark).
4. **Generates a thumbnail** from the final clip.

The result is an optimized, ready-to-upload video plus its cover image.

## How it works

The core logic lives in [`utils.py`](utils.py), which wraps a bundled `ffmpeg` binary. Each function builds an FFmpeg command and runs it through `subprocess`:

| Function                                                         | What it does                                                                                                                                                                                                                                                                               |
|------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `make_intro(output_path, watermark_path=None, bg_color="white")` | Builds a 1s, 720×1280 intro clip (background `bg_color`) with a silent audio track. With a `watermark_path` the logo fades in centered; without one you get a plain card. Run once per school (`media/intro_baila.mp4`, `media/intro_sombras.mp4`, `media/intro_general.mp4`).             |
| `process_video(video_path, output_file, watermark_path=None)`    | Scales the source to 720×1280 and writes a **near-lossless intermediate** (`libx264`, `crf 16`) — the real compression happens in `concat_video`, so the file isn't squeezed twice. Pass a `watermark_path` to overlay the logo in the bottom-right corner; omit it for an unbranded file. |
| `concat_video(intro_path, video_path, output_path)`              | Concatenates the intro and the processed video into a single file (video + audio) and applies the **final H.265 encode** (`libx265`, `preset slow`, `crf 22`, `+faststart`).                                                                                                               |
| `get_thumbnail(video_path, thumbnail_path)`                      | Extracts a single high-quality frame at the 5-second mark as the thumbnail.                                                                                                                                                                                                                |

Three notebooks orchestrate these steps over a whole folder of clips:

- [`baila_corazon.ipynb`](baila_corazon.ipynb) — **Baila Corazon**: `media/baila_logo.png` as watermark, white intro
  with the logo, output prefixed `baila_`.
- [`sombras_latinas.ipynb`](sombras_latinas.ipynb) — **Sombras Latinas**: `media/sombras_logo.jpg`, **black** intro (the
  logo sits on black); for the corner watermark the black is keyed out once into `media/sombras_logo_wm.png`. Output
  prefixed `sombras_`.
- [`general.ipynb`](general.ipynb) — the **no-logo** pipeline: same four steps, but nothing is branded. The intro is
  still there, just a plain white card without the watermark. Output prefixed `gen_`.

### Encoding choices

- **Codec:** H.265 / HEVC (`libx265`, `-tag:v hvc1`) for strong compression at good quality.
- **Resolution:** 720×1280 (vertical 9:16).
- **Quality:** `crf 22`, no bitrate ceiling. Raise the CRF (24/26) for smaller files. Don't re-add `-maxrate`/
  `-bufsize`: the `concat` filter emits a bogus framerate, x265 sizes its VBV budget from it and throttles the video
  to ~300 kb/s whatever the CRF says.
- **One lossy pass:** `process_video` only builds a near-lossless intermediate; all the compression is in
  `concat_video`.
- **Web ready:** `-movflags +faststart` so playback can start before the full file is downloaded.

## Requirements

- Python 3.9+
- [`tqdm`](https://pypi.org/project/tqdm/) (for the progress bar in the notebook)
- An `ffmpeg` binary. The project expects it at `./ffmpeg` (see the `ffmpeg_path` variable in `utils.py`). Either drop a static FFmpeg build there or change `ffmpeg_path` to your system FFmpeg (e.g. `"ffmpeg"`).

```bash
pip install tqdm
```

## Folder layout

```
.
├── ffmpeg                 # FFmpeg binary (expected at ./ffmpeg)
├── utils.py               # FFmpeg command wrappers
├── baila_corazon.ipynb    # Batch-processing notebook (Baila Corazon)
├── sombras_latinas.ipynb  # Batch-processing notebook (Sombras Latinas)
├── general.ipynb          # Batch-processing notebook (no logo)
├── media/
│   ├── baila_logo.png     # Baila Corazon logo
│   ├── sombras_logo.jpg   # Sombras Latinas logo
│   └── intro_*.mp4        # Generated by make_intro()
├── to_compress/           # Drop your source .mp4 files here
├── compressed/            # Output videos (baila_ / sombras_ / gen_<name>.mp4)
└── thumbnail/             # Output thumbnails (baila_ / sombras_ / gen_<name>.jpg)
```

## Usage

### 1. Create the intro (once)

```python
from pathlib import Path
from utils import make_intro

make_intro(
    output_path=Path("media/intro_baila.mp4"),
    watermark_path=Path("media/baila_logo.png"),
)
```

### 2. Batch-process a folder of clips

Place your `.mp4` files in `to_compress/` and run:

```python
import os
from pathlib import Path
from tqdm import tqdm
from utils import process_video, concat_video, get_thumbnail

source_folder = Path("to_compress")
output_folder = Path("compressed")
output_folder.mkdir(parents=True, exist_ok=True)

for name in tqdm(os.listdir(source_folder)):
    if not name.endswith(".mp4"):
        continue

    # 1. Watermark + scale (intermediate)
    process_video(
        video_path=source_folder / name,
        output_file=Path("media/temp.mp4"),
        watermark_path=Path("media/baila_logo.png"),
    )

    # 2. Prepend the intro + final compression
    concat_video(
        intro_path=Path("media/intro_baila.mp4"),
        video_path=Path("media/temp.mp4"),
        output_path=output_folder / ("baila_" + name),
    )

    # 3. Generate the thumbnail
    get_thumbnail(
        video_path=output_folder / ("baila_" + name),
        thumbnail_path=Path("thumbnail") / ("baila_" + name.replace(".mp4", ".jpg")),
    )
```

You'll get a compressed, watermarked, intro-prefixed `baila_<name>.mp4` in `compressed/` and a matching
`baila_<name>.jpg` in `thumbnail/`.

### 3. Batch-process without the logo

Run [`general.ipynb`](general.ipynb) instead — same four steps, same encoder, nothing branded. Build the unbranded intro
once, then omit `watermark_path` when compressing:

```python
# Once: a plain white 1s intro, no watermark
make_intro(output_path=Path("media/intro_general.mp4"))

for name in tqdm(os.listdir(source_folder)):
    if not name.endswith(".mp4"):
        continue

    # 1. Scale — no watermark overlay
    process_video(video_path=source_folder / name, output_file=Path("media/temp.mp4"))

    # 2. Prepend the unbranded intro + final compression
    concat_video(
        intro_path=Path("media/intro_general.mp4"),
        video_path=Path("media/temp.mp4"),
        output_path=output_folder / ("gen_" + name),
    )

    # 3. Generate the thumbnail
    get_thumbnail(
        video_path=output_folder / ("gen_" + name),
        thumbnail_path=Path("thumbnail") / ("gen_" + name.replace(".mp4", ".jpg")),
    )
```

The `gen_` prefix keeps these outputs from colliding with the branded `baila_` ones, so both pipelines can share
`compressed/` and `thumbnail/`.

Want a *different* logo on the intro rather than none? No code change needed — pass any image as `watermark_path`:

```python
make_intro(output_path=Path("media/intro_other.mp4"), watermark_path=Path("media/other_logo.png"))
# Logo on a dark background? Match the card:
make_intro(output_path=Path("media/intro_sombras.mp4"), watermark_path=Path("media/sombras_logo.jpg"), bg_color="black")
```

## Example

Given `to_compress/dance01.mp4`, the pipeline produces:

- `compressed/baila_dance01.mp4` — 720×1280 H.265 video, watermarked, with the branded intro, ready for upload.
- `thumbnail/baila_dance01.jpg` — a cover frame taken at the 5-second mark.

## Notes

- Each function returns `True` on success and `False` on failure (FFmpeg errors are printed to stdout).
- Tune `crf` and `preset` in `ENCODE_ARGS` (top of `utils.py`) to trade off file size against quality.
