# Wallpaper Sorter - 2.3.5

Sort wallpapers by their resolution.

## Installation

### Pipx

```shell
pipx install git+https://github.com/jaypikay/wpsrt
```

### UV

```shell
uv tool install git+https://github.com/jaypikay/wpsrt
```

## Usage

```shell
Usage: wpsrt [OPTIONS] [SOURCE] [TARGET]

  Sorts wallpapers from a source directory to a target directory.

  The sorting can be done based on different modes:

  - 'resolution': Sorts wallpapers into subdirectories named after their
                  resolution (e.g., '1920x1080').
  - 'ratio':      Sorts wallpapers into subdirectories named after their
                  aspect ratio (e.g., '16x9').
  - 'hash':       Calculates and displays perceptual hashes of wallpapers in
                  the target directory. (Note: This mode currently only
                  identifies potential duplicates by hash, it does not remove
                  them).

  Args:
    mode:   The sorting mode to use ('resolution', 'ratio', or 'hash').
    source: The path to the directory containing the wallpapers to sort.
    target: The path to the directory where the sorted wallpapers will be
            placed. If it doesn't exist, it will be created.

Options:
  -m, --mode [resolution|ratio|hash]
                                  Sort by resolution or aspect ratio.
  --help                          Show this message and exit.
```

**SOURCE** currently defaults to `~/Pictures/wallpapers` and **TARGET** to `~/Pictures/wallpapers/by-resolution`.

## wpgui key handler

`wpgui` follows sxiv's key-handler model. Press `Ctrl-x`, then a key. The
executable `~/.config/wpsrt/key-handler` runs as `key-handler <key>`
(`w`, `W`, `C-c`, ...) with file paths on stdin, one per line: the marked
files, or the selected file if none are marked. Marks: `m` toggle,
`M` invert, `u` clear.

```bash
install -Dm755 scripts/key-handler ~/.config/wpsrt/key-handler
```

The example script sets the wallpaper on `w` (swww, hyprpaper, feh or
GNOME) and copies paths on `y`.

## wpgui cache

Gallery previews are cached sxiv-style in `~/.cache/wpsrt/thumbnails/`.

```bash
wpgui --clean   # delete previews of images that no longer exist
wpgui --purge   # empty ~/.cache/wpsrt (including the onnx cache)
```
