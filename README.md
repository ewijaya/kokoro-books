# Kokoro Books

Make a chaptered M4B from an English ebook on your computer. Inspect the extracted paragraphs, preview a narrator, then convert selected chapters or a whole book. A persistent segment cache lets you interrupt a long render and pick up where you left off.

This early command-line release uses local Kokoro ONNX inference. No account, inference service or API key is required.

## Install

Use Python 3.11 or newer (3.12 recommended), [uv](https://docs.astral.sh/uv/), Git and a recent FFmpeg build with FFprobe, AAC, the ipod muxer and loudnorm. On macOS with Homebrew run `brew install uv ffmpeg`. Apple Silicon is the primary target. Linux and Windows playback and rendering need more testing.

```sh
git clone https://github.com/ewijaya/kokoro-books.git
cd kokoro-books
uv sync --locked --python 3.12
uv run kokoro-books setup
uv run kokoro-books doctor
```

Setup downloads two files from the [upstream release](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.1) and verifies SHA-256 before replacing anything. To reuse existing files, point `KOKORO_MODELS` at a directory containing kokoro-v1.0.onnx and voices-v1.0.bin. Run doctor to check the pinned hashes. Setup skips matching files. Use a dedicated directory because setup replaces mismatched files.

Budget roughly 350 MB for models, 200 MB for the environment and 375 MB per hour of narration for cached float samples and a 64 kb/s M4B. Leave additional space for temporary encodes and package downloads.

## First book

These examples use the activated project environment. Alternatively prefix each command with `uv run`.

```sh
source .venv/bin/activate
kokoro-books inspect novel.epub
kokoro-books inspect novel.epub --chapters 2 --text
kokoro-books preview novel.epub --chapters 2
kokoro-books convert novel.epub --chapters 2-4,6 --profile heart --bitrate 64
kokoro-books status
```

Numbers start at one and refer to the inspection list, which may include a preface, notes, or other matter. Select ranges to leave that material out. Preview takes up to three synthesis chunks from the first selected section. Convert without a range renders every section. Each job prints its directory and writes book.m4b, manifest.json and quality.json there. Copy the finished M4B anywhere you like.

| Input | Reading strategy |
| --- | --- |
| EPUB | OPF spine order, nested NCX and EPUB navigation targets, heading boundaries and inline text. Headings label markers and are excluded from speech. JPEG and PNG covers declared in the package are supported. |
| PDF | One chapter per selected page. Short identical margins on at least four pages and 80% of the selection are removed with a warning. A page without text stops extraction. Inspect for layout errors. |
| TXT | UTF-8, blank lines between paragraphs, one chapter per file. |

```sh
kokoro-books inspect paper.pdf --pages 4-8 --text
kokoro-books convert paper.pdf --pages 4-8 --profile george
kokoro-books batch first.txt second.epub --profile emma
```

Batch runs sequentially and stops on error. EPUB notes are included by default. Use `--omit-notes` for semantically tagged EPUB notes and references. The manifest records extracted paragraphs, normalized text and pronunciation substitutions separately. Normalization uses NFC, collapses whitespace and removes soft hyphens. Visible hyphens remain intact.

## Calibre

Close Calibre before reading a library. The default is `~/Calibre Library`. Add `--library "/path/to/library"` to any Calibre command. Replace 42 with an ID from your own search.

```sh
kokoro-books calibre list
kokoro-books calibre search "Eliot"
kokoro-books calibre inspect 42
kokoro-books calibre preview 42 --chapters 2
kokoro-books calibre convert 42 --chapters 2-3 --profile heart
```

List and simple substring search run [calibredb](https://manual.calibre-ebook.com/generated/en/calibredb.html) against a temporary metadata copy. Put it on PATH or use the standard macOS app location. To resolve files the reader queries the library database in immutable read-only mode, preferring EPUB, then PDF, then TXT. This depends on Calibre's schema. Avoid concurrent edits.

## Narrators

Run `kokoro-books profiles` for presets and `kokoro-books voices` for the installed voice inventory. Only English profiles are supported.

| Profile | Voice | Accent |
| --- | --- | --- |
| heart (default) | af_heart | American |
| george | bm_george | British |
| george-spanish | bm_george | British, Castilian respellings of Spanish names |
| emma | bf_emma | British |
| michael | am_michael | American |
| isabella | bf_isabella | British |
| lily | bf_lily | British |

Start with Heart at 1.0 or try George for a British male voice. Compare the same passage before rendering a book. Blending is experimental and may make little audible difference.

Copy a [stock TOML](src/kokoro_books/profiles/heart.toml) outside the checkout and pass `--profile ./my-reader.toml`. All fields below except dictionary are required.

```toml
id = "quiet-reader"
name = "Quiet Reader"
description = "Experimental English blend"
language = "en-us"
accent = "American"
status = "experimental"
genres = ["general"]
speed = 0.97
sentence_ms = 120
paragraph_ms = 350
chapter_ms = 1000

[voices]
af_heart = 0.75
bf_emma = 0.25

[dictionary]
"Quay" = "Key"
```

IDs start with a lowercase ASCII letter and allow lowercase letters, digits, hyphens and underscores. Use en-us or en-gb, tested or experimental status, a list of genre strings and positive stock voice weights totaling one. Speed is 0.5 through 2.0. Pauses are integer milliseconds from 0 through 10000. Sentence pause is passed to Kokoro and also used between chunks. Paragraph and chapter gaps replace the final chunk gap. Dictionary entries are case-sensitive literal substitutions at word boundaries in file order. Inspect names and abbreviations carefully.

## Colab GPU

With a Colab subscription and an authenticated [google-colab-cli](https://github.com/googlecolab/google-colab-cli), render on a Colab GPU instead of locally:

```sh
uv run python scripts/colab_render.py --calibre 4925 --profile george-spanish --chapters 1,7-115
uv run python scripts/colab_render.py book.epub --gpus L4,T4
```

The script builds a wheel of the checkout, tries `--gpus` in order (default H100, G4, A100, L4, T4) and retries every `--retry` seconds for up to `--max-wait`. It uploads the book and any local profile TOML, installs onnxruntime-gpu and the models, and renders detached on the VM, polling progress every `--poll` seconds. The finished job is downloaded to `~/.kokoro-books/jobs`, where status, verify and cover embedding work as usual. The session is stopped on success, failure or interrupt. A T4 measured about 15× real time against about 3× on an Apple M1 CPU. Check `colab usage` for compute-unit rates. Faster GPUs cost more per hour, and the uploaded book and audio stay in your Google account's runtime until it stops.

## Resume and check

```sh
kokoro-books status
kokoro-books resume JOB_ID
kokoro-books resume JOB_ID --segment 7
kokoro-books resume JOB_ID --chapter 2
kokoro-books verify ~/.kokoro-books/jobs/JOB_ID/book.m4b
```

Replace JOB_ID with the printed identifier. Resume uses the saved plan. A stopped job can still say rendering or packaging. Run only one writer per job. Segment and chapter regeneration use one-based positions within the job. For edited sources start another conversion. Unchanged chunks reuse checksummed audio keyed by text, profile and model hashes. A profile change invalidates that profile's cache. Missing or damaged entries are rebuilt as needed.

FFmpeg measures integrated loudness in a first pass, then applies one fixed gain to −19 LUFS with a 24 kHz lookahead limiter that keeps AAC true peaks under −2 dBTP, and encodes AAC once. This is about 2.5 times faster than single-pass loudnorm, which resamples to 192 kHz. The gain is saved as gain_db in the manifest. Bitrate choices are 48, 64, 80, 96 and 128 kb/s. Narrator appears in composer and comment. Verification checks the audio format, chapter timeline and decoded samples. With the adjacent job manifest it also compares expected markers, metadata and cover presence. Review quality.json for duration, silence and peak warnings. These heuristics cannot detect every skipped or mispronounced word. Listen across chapter boundaries before relying on the result.

## Operational notes

- A historical 436-word Heart trial on an M1 MacBook Air with 8 GB RAM generated 148.2 seconds of speech in 45.3 seconds, about 3.27× real time. Throughput varies with text, temperature and system load.
- If setup reports a checksum error, check the upstream release and file version. Do not disable integrity checks. If encoding fails, check free space and FFmpeg capabilities, then resume.
- Use trusted, DRM-free files. Encrypted resources, including some obfuscated fonts, are rejected. No OCR. Malformed XHTML, decorative headings, split chapters, tables and multi-column PDFs can produce imperfect sections. Review the inspection output.
- Apple Books and Smart AudioBook Player are playback targets. Device compatibility has not been confirmed.
- Treat the entire `~/.kokoro-books` directory as private. It holds unencrypted book text, metadata, covers, models, cache and recordings. Set `KOKORO_BOOKS_HOME` to move it. After closing all jobs you may remove cache files to reclaim space at the cost of future synthesis. No book data is sent to a service by the application.

## Licensing

Original code is [MIT](LICENSE). Thanks to [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx) (MIT), [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) (Apache 2.0), ONNX Runtime and [FFmpeg](https://ffmpeg.org/). Models, voice assets and external programs are distributed separately by their respective maintainers. This source license grants no rights to books, artwork or third-party assets. Before redistributing weights review the [Apache 2.0 conditions](https://www.apache.org/licenses/LICENSE-2.0), retain applicable license and attribution notices, identify changes and check voice asset terms separately.

See [Contributing](CONTRIBUTING.md) for tests and profile submissions.
