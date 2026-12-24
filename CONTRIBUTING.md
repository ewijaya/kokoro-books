# Contributing

Run `uv sync --locked --python 3.12`, then `uv run pytest`, `uv run ruff format src tests` and `uv run ruff check src tests`. With models installed and FFmpeg on PATH, run `KOKORO_TEST_MODEL=1 uv run pytest` to exercise inference, cache recovery and encoding. Continuous integration skips this test.

For a narrator, copy a TOML file under src/kokoro_books/profiles. Match its filename to its new ID, start with experimental status, and preview a short original passage. In the pull request explain the intended use, voice weights and any listening tests. Use stock voices only. Avoid impersonation, real narrator names and claims of emotional improvement.

Include a regression test for fixes. Keep fixtures small and original. Review the staged diff and file list for private paths, books, metadata, keys and binary files. Contributions are under the MIT license.
