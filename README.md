# CompressVideoXBaila

A small, FFmpeg-powered batch pipeline to **brand, compress and prepare vertical (9:16) dance videos** for social platforms such as Instagram Reels, TikTok and YouTube Shorts.

For every source clip the pipeline:

1. **Watermarks** the video (logo placed in the bottom-right corner).
2. **Compresses** it to web-friendly H.265, at most 720×1280, without upscaling or stretching.
3. **Prepends a branded intro** (a 1-second white card with a fade-in watermark).

The result is an optimized, ready-to-upload video.

## How it works

The core logic lives in [`utils.py`](utils.py), which wraps a bundled `ffmpeg` binary. Each function builds an FFmpeg command and runs it through `subprocess`:

| Function                                                            | What it does                                                                                                                                                                                                                                                                   |
|---------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `make_intro(output_path, watermark_path=None, bg_color="white")`    | Builds a 1s, 720×1280 intro clip (background `bg_color`) with a silent audio track. With a `watermark_path` the logo fades in centered; without one you get a plain card. Run once per school (`media/intro_baila.mp4`, `media/intro_sombras.mp4`, `media/intro_general.mp4`). |
| `process_video(video_path, output_file, watermark_path=None)`       | Fits the source inside 720×1280, preserving aspect ratio and never enlarging it; writes a high-quality intermediate (`libx264`, `crf 16`). The watermark scales with the video width.                                                                                          |
| `concat_video(intro_path, video_path, output_path, *, source_path)` | Fits the intro/outro cards to the intermediate and normalizes their frame rates. Tries H.265 CRF 22, then two-pass encoding if necessary to meet the original file's size budget.                                                                                              |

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
- **Resolution:** fits inside 720×1280, keeping smaller sources at their original size (rounded down to even
  dimensions).
- **Quality and size:** first try `crf 22`. Accept only files at most **95% of the original bytes**, including both
  cards.
  If needed, encode in two passes with `video bitrate = target bytes × 0.97 × 8 / final duration − audio bitrate`.
  The 3% reserve covers muxing and rate-control variation. Two-pass encoding allocates the video budget across easy
  and complex scenes; it can take two additional encodes. Audio uses AAC at up to 128 kb/s, never a higher target than
  the original audio's reported bitrate. `TARGET_SIZE_RATIO` in `utils.py` controls the size target.
- **Final check:** only publish an output whose actual size meets the budget. If encoding fails, the budget is too
  small, or the result still exceeds it, return `False` and preserve any existing destination. Further lossy encoding
  cannot guarantee unchanged visual quality, especially for already compressed sources.
- **Intermediate:** `process_video` uses CRF 16 to limit additional generation loss before the final encode.
- **Frame rate:** cards and video use the intermediate's nominal frame rate, explicitly set before encoding.
- **Web ready:** `-movflags +faststart` so playback can start before the full file is downloaded.

## Requirements

- Python 3.9+
- [`tqdm`](https://pypi.org/project/tqdm/) (for the progress bar in the notebook)
- An `ffmpeg` binary. The project expects it at `./ffmpeg` (see the `ffmpeg_path` variable in `utils.py`). Either drop a static FFmpeg build there or change `ffmpeg_path` to your system FFmpeg (e.g. `"ffmpeg"`).
- `ffprobe` on `PATH` (normally installed with FFmpeg), or set `ffprobe_path` in `utils.py`.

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
└── compressed/            # Output videos (baila_ / sombras_ / gen_<name>.mp4)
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
from utils import process_video, concat_video

source_folder = Path("to_compress")
output_folder = Path("compressed")
output_folder.mkdir(parents=True, exist_ok=True)

for name in tqdm(os.listdir(source_folder)):
    if not name.endswith(".mp4"):
        continue

    # 1. Watermark + scale (intermediate)
    if not process_video(
        video_path=source_folder / name,
        output_file=Path("media/temp.mp4"),
        watermark_path=Path("media/baila_logo.png"),
    ):
        continue

    # 2. Prepend the intro + final compression
    if not concat_video(
        intro_path=Path("media/intro_baila.mp4"),
        video_path=Path("media/temp.mp4"),
        output_path=output_folder / ("baila_" + name),
        source_path=source_folder / name,
    ):
        continue

```

You'll get a compressed, watermarked, intro-prefixed `baila_<name>.mp4` in `compressed/`.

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
    if not process_video(video_path=source_folder / name, output_file=Path("media/temp.mp4")):
        continue

    # 2. Prepend the unbranded intro + final compression
    if not concat_video(
        intro_path=Path("media/intro_general.mp4"),
        video_path=Path("media/temp.mp4"),
        output_path=output_folder / ("gen_" + name),
        source_path=source_folder / name,
    ):
        continue

```

The `gen_` prefix keeps these outputs from colliding with the branded `baila_` ones, so both pipelines can share
`compressed/`.

Want a *different* logo on the intro rather than none? No code change needed — pass any image as `watermark_path`:

```python
make_intro(output_path=Path("media/intro_other.mp4"), watermark_path=Path("media/other_logo.png"))
# Logo on a dark background? Match the card:
make_intro(output_path=Path("media/intro_sombras.mp4"), watermark_path=Path("media/sombras_logo.jpg"), bg_color="black")
```

## Example

Given `to_compress/dance01.mp4`, the pipeline produces:

- `compressed/baila_dance01.mp4` — H.265 video up to 720×1280, watermarked, with branded intro/outro cards, ready for
  upload.

## Notes

- Each function returns `True` on success and `False` on failure (FFmpeg errors are printed to stdout).
- Tune `TARGET_SIZE_RATIO` for the byte budget and `preset` in `ENCODE_ARGS` for encoding speed versus efficiency.
