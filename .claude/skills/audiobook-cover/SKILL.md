---
name: audiobook-cover
description: Create a premium, retail-quality square audiobook cover (Audible/ACX grade, 2400x2400 JPEG) from a book's existing Kindle or print cover in the local Calibre library, generating the artwork with the Codex built-in imagegen skill, adding a thin diagonal AUDIOBOOK corner sash, then optionally embedding it into a kokoro-books M4B. Use when the user asks for an "audiobook cover", "Audible-style cover", "square cover for the M4B", or to "make/replace the cover" of an audiobook made with kokoro-books.
---

# Premium Audiobook Cover from a Calibre Cover (`audiobook-cover`)

The Calibre cover is the **reference**. The Codex built-in `image_gen` tool (via the `imagegen` skill) **recreates** it as a square cover. Do not just letterbox, pad or upscale the portrait cover, and do not make the artwork with Pillow, SVG or HTML. Calibre covers are often small (around 450×680), so the art has to be regenerated at full resolution.

Every finished cover carries a thin diagonal **AUDIOBOOK** sash in one corner (step 4). The sash is a deterministic overlay on the approved artwork, never part of the Codex prompt.

`SKILL_DIR` is the directory this file was loaded from. `COVER="python3 $SKILL_DIR/scripts/cover.py"`. The `label` step needs Pillow: `LABEL="uv run -q --with pillow python $SKILL_DIR/scripts/cover.py label"`.

## 1. Get the source cover and metadata

Find the Calibre ID with `kokoro-books calibre search "<title>"` (or `list`). Then run:
```bash
$COVER source <calibre_id> [--library "~/Calibre Library"]
```
This copies `cover.jpg` to `~/.kokoro-books/covers/<id>/source.jpg` and prints JSON with the title, authors, series, publisher, year, source size and `work` dir. It reads Calibre read-only.

**Read `source.jpg` yourself** and write down:
- **Verbatim text.** Use the title, subtitle and author exactly as printed on the cover. Compare them with the Calibre metadata to catch OCR-style misreads. If the cover shows the author as a surname only (e.g. "Weil"), keep it that way. Leave out series, imprint lines, blurbs, review quotes and "Foreword by" lines unless the user asks for them.
- **Design DNA.** Note the key artwork/motif, the palette (name the colours and approximate hex), the typeface style (geometric sans, old-style serif, script, slab…), the type hierarchy, and the publisher's series template, if it has one (e.g. Penguin Classics bands, Routledge Classics black field with a white title bar).

If the source is not a real cover (a placeholder, a generic Calibre cover or a text-only stub), stop and tell the user.

## 2. Generate with Codex `imagegen`

Write the prompt to `<work>/prompt-N.txt` using the template below. Then run Codex non-interactively with the source attached as an input image. Use `command` so the user's shell wrapper doesn't add `--dangerously-bypass-approvals-and-sandbox`:
```bash
cd "<work>" && command codex exec -i source.jpg -s workspace-write --skip-git-repo-check -C "<work>" < prompt-N.txt
```
Run it with a 600000 ms timeout. A render takes 1–3 minutes. Codex saves to `~/.codex/generated_images/<session>/ig_*.png`, and the prompt tells it to copy the result to `<work>/raw-N.png`. If `raw-N.png` is missing, find the newest `ig_*.png` under `~/.codex/generated_images/` that is newer than the prompt file. If the built-in tool is unavailable, say so. **Do not** switch to the imagegen CLI fallback (it needs `OPENAI_API_KEY`) unless the user explicitly says to.

Prompt template (fill in every `<…>` and remove the lines that don't apply):
```text
Use the $imagegen skill with the built-in image_gen tool (not the CLI fallback).

Use case: style-transfer
Asset type: premium retail audiobook cover (Audible / Apple Books storefront), square 1:1
Primary request: Recreate the attached book cover as a square audiobook cover of the same edition, as the publisher's own design team would make it for the Audible release.
Input images: Image 1: the existing print/Kindle cover — the reference for artwork, palette, typography and layout language. Do not copy it at low resolution; redraw it crisply at full resolution.
Composition/framing: exactly square 1:1, full-bleed. Recompose the portrait layout for a square: widen the composition by naturally extending the background and artwork, and keep the key motif (<motif>) as the visual anchor. No borders, frames, letterboxing, drop shadows, 3D book mockups, devices or hands. Keep all text at least 6% in from every edge.
Style/medium: <faithful to the original: e.g. flat minimalist graphic design / oil painting / photographic>, print-grade, retail-finished
Color palette: <palette with hex values from the original>
Typography: <typeface style and hierarchy from the original>. The title must stay large and readable at a 200 px thumbnail; the author name is clearly secondary but prominent.
Text (verbatim, and nothing else): title "<Title>"; <subtitle "<Subtitle>";> author "<Author as printed>". Spell exactly: <T-I-T-L-E letter by letter for any tricky words>.
Constraints: no other text of any kind — no "Unabridged", "Audiobook" (the sash is added afterwards), narrator credits, Audible or publisher logos, taglines, quotes, barcodes or prices. No pseudo-text, smudged lettering or watermark. Keep the original's identity recognisable at a glance.
Avoid: AI artefacts, warped letterforms, extra fingers or faces, muddy gradients, over-sharpening, generic stock imagery not present in the original.

Generate at the largest square size the tool supports (2048x2048 or larger if possible).
After generating, copy the final PNG to ./raw-<N>.png in the current directory and print its absolute path and pixel dimensions. Do not edit any other files.
```

## 3. Inspect, iterate, finalize

1. Look at `raw-N.png` and check it carefully:
   - The text is spelled **exactly** as specified. Check it letter by letter.
   - There is no extra text and no garbled glyphs.
   - The motif and palette are faithful to the original.
   - Nothing important is cropped or touching an edge.
   - It is square.
2. If anything fails, write `prompt-(N+1).txt` with **one** targeted correction, repeat the invariants, and regenerate. Allow up to 4 attempts, then show the user the best one and say what's still wrong.
3. Finalize it to retail spec: square, sRGB, 72 dpi, JPEG q92, 2400×2400 by default (ACX minimum). Pass `--size 3000` if the user wants Apple Books size.
   ```bash
   $COVER finalize "<work>/raw-N.png" "<work>/cover.jpg"
   ```
   It also writes `cover-thumb.jpg` (240 px). **Read the thumbnail** and confirm the title is readable at storefront size. The built-in `image_gen` currently returns squares at **1254×1254** even when asked for 2048, so `upscaled: true` is expected: tell the user the native render size. Flat graphic covers survive the ~1.9× upscale well; for photographic or finely detailed art, mention that a native 2880×2880 render needs the imagegen CLI fallback (`gpt-image-2`, requires `OPENAI_API_KEY`), and use it only if they opt in.

## 4. Add the AUDIOBOOK sash (required)

Overlay the label on the finished art. **Do not** ask Codex to add it: regenerating the whole image just for a label redraws faces and lettering and makes them drift. The overlay keeps the approved art pixel-for-pixel and gives crisp type. Keep `cover.jpg` clean and write the labelled version beside it:
```bash
$LABEL "<work>/cover.jpg" "<work>/cover-audiobook.jpg" --corner <br|bl|tr|tl> --bg "<hex>" --fg "<hex>"
```
The sash is a band 4.2% of the width thick, centred across the chosen corner and set in about 23.5% from both edges (`--thickness` and `--inset` are fractions of the width). The text is spaced-out Avenir Next Demi Bold. On `br`/`tl` it reads upwards; on `bl`/`tr` it reads downwards.

**Choose the corner per cover.** The bottom right is not always right. Look at the triangle each corner covers, out to about a quarter of the width along both edges. Pick the corner whose triangle holds **no lettering, no faces and none of the key motif**: quiet background, dark clothing, sky or plain field. If several are clear, prefer bottom right, then bottom left, then top right, then top left. If none is clear, reduce `--inset` (no lower than 0.18) for a smaller corner. If that still collides, show the user the best option and say what it touches.

**Choose colours from the cover's palette.** The sash takes an accent colour from the cover, and the text takes the darkest (or lightest) palette colour so it contrasts with the sash. The sash must also stand out from whatever is under it: an orange sash over an orange balloon disappears, so either change corner or use another palette colour. Default to `#FFFFFF` with `#111111` text only when the cover has no usable accent.

Keep the text as `AUDIOBOOK`. Never use "Audible", "Only from Audible" or Audible's yellow-sash trade dress. Don't add "Unabridged" or a "Read by" line unless the user asks, and never credit the synthetic kokoro voice as a narrator. **Read `cover-audiobook.jpg`** and confirm the sash clears all text and faces and that its own lettering is legible.

## 5. Embed into the audiobook (optional)

kokoro-books jobs live at `~/.kokoro-books/jobs/<job_id>/book.m4b` (see `kokoro-books status`). Embedding never re-encodes the audio and never overwrites the original:
```bash
$COVER embed ~/.kokoro-books/jobs/<job_id>/book.m4b "<work>/cover-audiobook.jpg" [--out "<dest>.m4b"]
```
The default output is `book-cover.m4b` next to the input. The script checks for exactly one `attached_pic` stream and reports the chapter count. Leave `book.m4b` and the job manifest alone so `kokoro-books verify` still matches the job.

## 6. Report

Give the `cover-audiobook.jpg` path (and the clean `cover.jpg`), the size, the attempt count, and the sash corner and colours with a few words on why that corner. If embedded, also give the M4B path. Include the final prompt and a one-line note on how it departs from the source layout. These covers are derived from the publisher's artwork and are for **private listening only**, in line with the redistribution boundaries in the kokoro-books README.
