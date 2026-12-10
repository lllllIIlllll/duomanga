# DuoManga

A lightweight Python CLI for converting manga into Japanese-style, right-to-left fixed-layout EPUB3 books, optimised for reading on iPhone Duo with Apple Books.

Designed to display a single page in portrait and a two-page spread in landscape, while preserving the original image quality wherever possible.

## Features

- Convert ZIP, CBZ, image directories and image-only EPUB files.
- Batch-convert a folder of image directories and ZIP/CBZ archives into separate EPUBs.
- Right-to-left (RTL) page progression.
- Automatic spread selection for portrait and landscape reading.
- Preserve original JPEG and PNG data when no image processing is required.
- Automatically split double-page images, right half first.
- Natural filename sorting (`1.jpg`, `2.jpg`, `10.jpg`) for archives and directories.
- Recursive image discovery, including nested chapter folders.
- SVG-based fixed-layout rendering with zero margins and preserved aspect ratios.
- Custom book metadata, viewport dimensions and output filenames.
- No GUI or external conversion tools required.

## Installation

### Requirements

- Python 3.9 or newer (a currently supported Python version is recommended).
- [Pillow](https://pillow.readthedocs.io/), version 9.1 or newer, compatible with your Python version.

Download [`duomanga.py`](duomanga.py) from this repository and install the dependency:

```bash
python -m pip install Pillow
```

Use `python3` instead of `python` if required by your system. A virtual environment is recommended on Linux distributions that manage system Python packages.

## Usage

### Convert an archive

```bash
python duomanga.py manga.zip
python duomanga.py manga.cbz
```

### Convert an image directory

```bash
python duomanga.py "Manga Folder"
```

Images in subdirectories are included automatically. Hidden files, `__MACOSX` folders and non-image files are ignored.

### Batch-convert a folder of books

```bash
python duomanga.py manga --batch
```

Each immediate subdirectory or ZIP/CBZ archive becomes a separate book. For example, `manga/book1.zip`, `manga/book2/`, `manga/book3/` and `manga/book4.zip` produce four files: `manga/book1-japanese.epub` through `manga/book4-japanese.epub`.

Chapter folders inside each book are included in that book, not converted separately. Existing EPUBs, loose images, hidden entries and `__MACOSX` are ignored when discovering books.

To save all books in a different directory (created automatically):

```bash
python duomanga.py manga --batch -o epubs
```

The output directory itself is excluded from book discovery. Layout and metadata options apply to every book; `--title` also controls each output filename, so use it only when a shared title is intended. Existing output files are never overwritten, including filename collisions between books. A failed book is reported without stopping the remaining conversions; the command exits with a nonzero status if any book fails.


### Rebuild an existing EPUB

```bash
python duomanga.py manga.epub
```

Existing EPUBs must contain one distinct image per readable spine item. The converter rebuilds the book layout and navigation rather than retaining the original publisher's complete EPUB structure.

### Set a title and author

```bash
python duomanga.py manga.zip --title "Manga Title" --author "Author Name"
```

Output: `Manga Title.epub`

In regular and batch modes, names matching `[Author] Title` supply missing title and author metadata. For files, the archive extension is ignored; for directories, the full directory name is used.

Each flag overrides its corresponding field independently. Existing EPUB metadata takes priority over inferred values. Names that do not match retain the existing defaults.

### Specify the output filename

```bash
python duomanga.py manga.zip -o output.epub
```

By default, the output is saved alongside the input. An explicitly supplied title, existing EPUB title or title inferred from `[Author] Title` is used as the filename when available; otherwise, the input name is used with a `-japanese.epub` suffix. Existing output files are not overwritten.

## Apple Books layout

The default configuration is based on a working Apple Books layout tested on iPhone Duo:

| Setting | Default |
| --- | --- |
| EPUB layout | Fixed layout (`pre-paginated`) |
| Logical viewport | 1129 × 1600 |
| Reading direction | Right-to-left |
| Orientation | Automatic |
| Spread mode | `auto` |
| Explicit page-side assignments | Disabled (except centred cover) |
| Raster image resizing | Disabled |
| Double-page image splitting | Enabled |

The logical viewport defines the page coordinate system, **not the resolution of the embedded image**. A 1428 × 2026 JPEG can remain at its original resolution while being displayed within a 1129 × 1600 viewport.

After conversion, open or share the resulting `.epub` file with Apple Books. Disable orientation lock if you want to switch between portrait and landscape.

### Compatibility fallback

If Apple Books displays two pages together in portrait, try the alternate layout:

```bash
python duomanga.py manga.zip --spread landscape --match-viewport
```

This matches raster image dimensions to the logical viewport, using high-quality Lanczos resampling and JPEG encoding where necessary. It may reduce image resolution or introduce additional JPEG compression.

To force single pages in both orientations:

```bash
python duomanga.py manga.zip --spread none
```

### Custom viewport (experimental)

```bash
python duomanga.py manga.zip --iphone-duo
```

This selects a 1878 × 2670 logical viewport. Alternatively, specify dimensions directly:

```bash
python duomanga.py manga.zip --width 1200 --height 1800
```

The larger viewport is **not enabled by default** because it showed inconsistent spread behaviour during Apple Books testing. It does not increase the resolution of source images unless `--match-viewport` is also enabled.

## CLI reference

| Option | Description |
| --- | --- |
| `input` | Image directory, ZIP, CBZ or image-only EPUB; parent directory with `--batch`. |
| `-o`, `--output PATH` | Explicit output filename, or output directory with `--batch`. |
| `--batch` | Convert each immediate image directory or ZIP/CBZ into a separate EPUB; ignore existing EPUBs. |
| `--title TITLE` | Override the book title (every book in batch mode). |
| `--author AUTHOR` | Override the book author. |
| `--language CODE` | Override the language code (Japanese `ja` for image inputs by default). |
| `--iphone-duo` / `--no-iphone-duo` | Enable or disable the 1878 × 2670 viewport preset. Disabled by default. |
| `--width N` | Override logical viewport width. |
| `--height N` | Override logical viewport height. |
| `--spread {auto,landscape,none,both}` | Select spread behaviour. Default: `auto`. |
| `--page-sides` / `--no-page-sides` | Enable or disable alternating left/right page assignments. Enabled by default for `landscape` and `both`, disabled for `auto`; `none` centres all pages. |
| `--match-viewport` / `--no-match-viewport` | Enable or disable raster resizing to fit the viewport. Disabled by default. |
| `--keep-spreads` | Keep landscape source images intact instead of splitting them. |
| `--no-blank` | Skip the default blank page after the cover for directories and image archives. |
| `--blank-after-cover` | Insert a blank after the cover, including for existing EPUB inputs. |
| `-h`, `--help` | Show command-line help. |

`--no-blank` and `--blank-after-cover` are mutually exclusive.

## Supported images

JPEG, PNG, WebP, GIF, BMP, TIFF and AVIF (subject to Pillow's available format support). Images that require conversion, EXIF orientation correction or splitting are generally saved as PNG. Animated or multi-frame images are not preserved as animations or multi-page documents.

## Limitations

- Layout and spread behaviour depend on the EPUB reader. The default and fallback configurations were tested on Apple Books, but compatibility with every book, device and reader is not guaranteed.
- Landscape images are assumed to be double-page spreads unless `--keep-spreads` is used.
- Images retain their aspect ratio; white borders already present in the source are not automatically cropped. A mismatched screen or image aspect ratio may leave margins.
- PDF files, text-based EPUBs and multi-image/tiled EPUB pages are not supported as conversion inputs.
- Rebuilding an EPUB does not preserve its original chapter navigation or all publisher metadata.

