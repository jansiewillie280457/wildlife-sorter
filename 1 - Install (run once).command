#!/bin/bash
# Installs everything Wildlife Sorter needs into this folder. Run once.
cd "$(dirname "$0")" || exit 1
echo "=== Installing Wildlife Sorter ==="

if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then
  osascript -e 'display dialog "Python 3 is needed first.\n\nIf a window asks to install the Command Line Developer Tools, click Install, wait for it to finish, then double-click this installer again.\n\nOtherwise install Python from python.org (the page will open now)." buttons {"OK"} default button "OK"'
  open "https://www.python.org/downloads/macos/"
  exit 1
fi
echo "Using $(python3 --version)"

if [ ! -x venv/bin/python ]; then
  python3 -m venv venv || { echo "Could not create the Python environment."; read -r -p "Press Enter to close"; exit 1; }
fi
venv/bin/python -m pip install --upgrade pip -q
echo "Downloading the AI software (about 1 GB, takes a few minutes)..."
venv/bin/python -m pip install torch open_clip_torch pillow || { echo "Install failed - check your internet connection and try again."; read -r -p "Press Enter to close"; exit 1; }
# Optional extras: iPhone HEIC photos and RAW files
venv/bin/python -m pip install pillow-heif -q || echo "(HEIC support not installed - JPG photos still work)"
venv/bin/python -m pip install rawpy -q || echo "(RAW support not installed - JPG photos still work)"

if ! command -v exiftool >/dev/null && [ ! -f exiftool/exiftool ]; then
  echo "Downloading ExifTool (writes the keywords into your photos)..."
  V=$(curl -fsSL https://exiftool.org/ver.txt)
  if [ -n "$V" ] && curl -fsSL -o exiftool.tar.gz "https://exiftool.org/Image-ExifTool-$V.tar.gz"; then
    tar xzf exiftool.tar.gz && rm -rf exiftool && mv "Image-ExifTool-$V" exiftool && rm exiftool.tar.gz
  else
    echo "Could not download ExifTool - sorting will work, but keywords will not be added."
  fi
fi

echo "Downloading the BioCLIP 2 species model (about 1.7 GB, only this once)..."
venv/bin/python wildlife_sorter.py --download-only || { echo "Model download failed - check internet and run again."; read -r -p "Press Enter to close"; exit 1; }

bash make_app.sh
echo
echo "=== All done! Drag a folder of photos onto 'Wildlife Sorter' on your Desktop. ==="
read -r -p "Press Enter to close"
