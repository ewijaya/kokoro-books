# Pronunciation dictionaries for Kokoro

Kokoro reads text through espeak-ng's **English** phonemizer (`en-gb` or `en-us`, from the profile's `language`). A profile `[dictionary]` swaps literal text before phonemization: keys are case-sensitive and matched at word boundaries, in file order. Values must be **English-style respellings**. Neither IPA nor inline phoneme markup works.

## Find candidates

```bash
uv run python $SKILL_DIR/scripts/names.py scan <calibre_id|file> --chapters <spec> --profile <profile>
```
This lists accented words, and capitalised words that are neither at a sentence start nor in `/usr/share/dict/words`, ranked by frequency. It marks words the profile already covers and shows espeak's **raw** phonemes, before any dictionary substitution. Prioritise by frequency × wrongness. A name read 30 times matters; one read once usually doesn't. Ignore words espeak already handles (common English exonyms such as Mexico and Spain; Opus Dei; Pamplona). Also look for abbreviations espeak spells out: `Fr` → "Father" (`ˌɛfˈɑː` otherwise). Check `Dr`, `St`, `Mgr` and `Bl` the same way.

## Iterate respellings

```bash
uv run python $SKILL_DIR/scripts/names.py try "Cassyahro" "Kass-yahro" "Por-teeyo" --lang en-gb
```
Read the IPA. `ˈ` marks primary stress and `ˌ` secondary. Keep the variant whose sounds **and stress** match the target language.

What worked for Spanish (Castilian) in `george-spanish`:
- **Accented spellings are often the best target.** espeak handles `Escrivá` (ˌɛskɹɪvˈɑː), `Doña`, `José` and `Peñon` well. When a book drops accents, map the unaccented form to the accented one (`Escriva` → `Escrivá`).
- **Hyphens split stress.** `Alba-ro`, `Gwada-loopay` and `Por-teeyo` give each part its own stress and fix words where espeak stresses the wrong syllable. Use hyphens sparingly, because too many make speech choppy.
- **Sound mappings:** Castilian c/z → `th` (`Feh-rath`, `Alba-thettay`); v → `b` (`Bee-thentay`); j/g before e/i → `h` (`Heemaynez`); ll → `y` (`Por-teeyo`); final e → `ay`/`eh`.
- **Traps:** `thy` reads as "thigh" (use `theeoo`); `-ez` endings can lose stress (`Heemaynez` keeps it); a capitalised leading syllable doesn't move stress.
- Compound names: `Josemaria` → `Hosema-reea` keeps a single word with stress on *rí*.

For other languages (Latin, Italian, French, German), apply the same method: write the target syllables, try 2–4 respellings, and keep the best.

## Where the dictionary lives

- Reusable across books (one voice + one language) → stock profile `src/kokoro_books/profiles/<voice>-<lang>.toml`, e.g. `george-spanish`. Extend it rather than forking, and commit it.
- Book-specific → a `.toml` outside the checkout; `colab_render.py` uploads a local `.toml` given to `--profile`.
- Profile `id` must equal the filename stem and match `[a-z][a-z0-9_-]*`. Set `status = "experimental"` until you've listened.

## Cost of changing a profile

Segment cache keys hash the **entire profile**. Any edit, even one dictionary entry, re-renders the whole book. Settle the dictionary **before** the full render. To hear it first, run a local `kokoro-books calibre preview <id> --profile <p> --chapters <n>` on a chapter dense with the names (3 segments, seconds) and `open` the M4B. Delete the preview job afterwards.
