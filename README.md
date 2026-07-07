# cobblers-doctools

Documentation utilities for Sphinx and reStructuredText workflows.

This repository packages two command-line tools:

- `rst-index-generator` analyzes reStructuredText content and inserts useful
  Sphinx index directives.
- `vaguely-literate` expands lightweight source-region directives in
  reStructuredText files into rendered code blocks.

## Installation

Install the tools and their dependencies with Poetry:

```bash
poetry install
```

Run commands through Poetry while developing:

```bash
poetry run rst-index-generator --help
poetry run vaguely-literate --help
```

## rst-index-generator

`rst-index-generator` walks a directory of `.rst` files, finds significant terms
with NLTK, and inserts Sphinx `index` directives where those terms appear.
Existing index directives are replaced so the generated index remains consistent
with the current document text.

Basic usage:

```bash
poetry run rst-index-generator docs/source
```

Useful options:

```bash
poetry run rst-index-generator docs/source --min-freq 4 --max-terms 75
poetry run rst-index-generator docs/source --dry-run
poetry run rst-index-generator docs/source --no-backup
poetry run rst-index-generator docs/source --verbose
```

By default, files are backed up with a `.bak` suffix before they are modified.
On first use, NLTK may download tokenizer and stop-word data.

## vaguely-literate

`vaguely-literate` processes a reStructuredText file and expands custom
directives that refer to marked regions in a source file. This is useful for
keeping examples in documentation synchronized with executable source code.

Basic usage:

```bash
poetry run vaguely-literate --source=example.py example.rst
```

Write to a separate output file:

```bash
poetry run vaguely-literate --source=example.py --output=rendered.rst example.rst
```

Supported source markers:

```python
# region setup
answer = 42
# endregion
```

Example reStructuredText input:

```rst
Example
=======

.. source-block:: setup

```

When no `--output` path is provided, `vaguely-literate` overwrites the input
reStructuredText file.

## Development

The source packages live under `src/`:

- `src/index_directives`
- `src/vaguely_literate`

Run the available tests with:

```bash
poetry run pytest
```
