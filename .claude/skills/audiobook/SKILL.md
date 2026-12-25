---
name: audiobook
description: Turn a book from the local Calibre library (or an EPUB/PDF/TXT) into a finished kokoro-books audiobook end to end - choose the narrated sections, settle the voice profile and foreign-name pronunciations, render on a Colab GPU, make and embed the premium cover, add to Apple Books, upload to Google Drive (and share only when permitted), then clean up. Use when the user asks to "make/do/create an audiobook of <book>", "narrate <book> with <voice>", "render <book>", or to share or deliver a kokoro-books audiobook.
---

# Book → finished audiobook (`audiobook`)

Run from the kokoro-books checkout. `SKILL_DIR` is this skill's directory. Commands use `uv run`. Job folders are `~/.kokoro-books/jobs/<id>/`.

Standing preferences: **render on Colab, fastest GPU first**, never as a full local render. Every audiobook gets the `audiobook-cover` cover with the AUDIOBOOK sash.

## 1. Find the book and choose what gets narrated

```bash
uv run kokoro-books calibre search "<title or author>"
uv run kokoro-books calibre inspect <id> --profile <profile>
uv run kokoro-books calibre inspect <id> --chapters <a-b> --text | cut -c1-200   # read suspects
```
Read every short or oddly named section before choosing. Usually **skip**: copyright/imprint pages, back-cover synopsis, tables of contents (EPUBs often contain two, one at each end, as dozens of 1–3-word "paragraphs"), lists of other titles, index. Usually **keep**: the title page (a short spoken opening), foreword/preface, all chapters with their part headings, afterword/postscript. Ask the user only if a section's status is genuinely unclear. Notes are included by default; add `--omit-notes` if they would interrupt the reading. Estimate length: words ÷ ~165 per minute.

## 2. Voice profile and pronunciations (settle before rendering)

Pick the voice the user names (`uv run kokoro-books profiles`). George is the British male voice, and `george-spanish` is George plus Castilian name respellings. Then scan for names espeak will mangle:
```bash
uv run python $SKILL_DIR/scripts/names.py scan <id> --chapters <spec> --profile <profile>
```
If frequent names are wrong, follow `references/pronunciation.md`: test respellings with `names.py try`, then extend the matching stock profile or create a book-specific one. **Any profile change invalidates the whole cache**, so finish this before step 3. Offer a quick local `preview` of a name-dense chapter when the dictionary is new.

## 3. Render on Colab

```bash
uv run python scripts/colab_render.py --calibre <id> --profile <profile> --chapters <spec> > <scratch>/colab-run.log 2>&1   # run_in_background
```
The script builds a wheel of the working tree, so uncommitted profiles are included. It tries H100 → G4 → A100 → L4 → T4, retrying every 60 s for up to an hour, renders detached on the VM, downloads the job and always stops the session. Read progress with `tail -1` on the log. Lines look like `HH:MM done/total elapsed ETA speed`. Measured on a T4: synthesis ~15× real time at 1.32 CU/hr, then a few minutes of packaging. Report the GPU obtained, its rate (`colab usage`) and the finish estimate. Don't poll with sleeps; the background task notifies on completion. Once the Colab render is confirmed progressing, stop any local render of the same book.

## 4. Cover (while it renders)

Invoke the `audiobook-cover` skill for the same Calibre ID in parallel with step 3. When the job is downloaded:
```bash
python3 .claude/skills/audiobook-cover/scripts/cover.py embed ~/.kokoro-books/jobs/<job>/book.m4b ~/.kokoro-books/covers/<id>/cover-audiobook.jpg
uv run kokoro-books verify ~/.kokoro-books/jobs/<job>/book-cover.m4b
```
`book-cover.m4b` is the deliverable. Leave `book.m4b` and the manifest untouched. Check `quality.json` warnings and report duration, chapter count and any warnings.

## 5. Deliver

- **Apple Books (Mac):** copy `book-cover.m4b` to a temp dir as `<Title> - <Author>.m4b`, then `open -a Books <that file>`. macOS privacy blocks reading the Books library, so ask the user to confirm it appears under **Audiobooks** (fallback: Books → File → Add to Library). Keep the temp copy until they confirm.
- **Google Drive (private):** `python3 scripts/drive_share.py <job>` uploads to `Audiobooks/<Title> - <Author>/` through the `gdrive` rclone remote. It uses the user's own Personal-mode OAuth client, with `drive.file` scope and `~/.config/google-api/credentials.json`. Uploads run at roughly 1 MB/s, so ~5 min for a ~280 MB book: run in the background.
- **Sharing:** add `--share` **only** if the book is public domain or the user confirms permission from the rights holder. Otherwise upload privately and explain why. `--share` creates an anyone-with-link URL and `whatsapp.txt`. Then copy the cover to the Desktop as `<Title> - <Author>.jpg`, `pbcopy < whatsapp.txt`, and tell the user to attach the JPEG with the message as caption. Check the link anonymously (`curl -sL -o /dev/null -w '%{http_code} %{url_effective}'` should end on `/file/d/.../view`, not a login page).

## 6. Clean up

Once `book-cover.m4b` verifies and nothing else is rendering (`uv run kokoro-books status`: no job in `rendering`/`packaging` state that will be resumed):
- Clear the segment cache: `find ~/.kokoro-books/cache -mindepth 1 -maxdepth 1 -type f -delete` (keep the folder; never touch `models/`, `covers/` or `jobs/`). Packaging reads the cache, so clear it only after embed.
- Offer to delete stopped partial jobs and preview jobs for this book. Inspect each manifest (title, state, profile) before `rm -r`.

## Gotchas

- `colab exec` fails after 30 s without output. Long remote work must run detached (colab_render.py does this). The Colab tab in the browser must not be interrupted or restarted.
- If `drive_share.py` uploads stall at 100% and silently restart, the remote is on rclone's shared client ID (403 rateLimitExceeded). Re-point it to the user's credentials (`rclone config update gdrive client_id=… client_secret=… config_refresh_token=true`, read from the JSON without printing). With `drive.file`, a new client ID cannot see files made under the old one.
- Never print OAuth secrets or tokens. Redirect rclone config output to a private log and delete it.
- Final report: the audiobook path, duration and chapters, cover, Books/Drive status, share link (if any), CU spent, and what was cleaned.
