#!/bin/bash
# Puts the "Wildlife Sorter" app on the Desktop.
# Run it inside the installed Wildlife Sorter folder (the one with "venv" in it).
# With UPDATE=1 it first downloads the newest program files from GitHub.
cd "${WS_DIR:-$(pwd)}" || exit 1
if [ ! -x venv/bin/python ]; then
  echo "This is not the installed Wildlife Sorter folder (no venv found here)."
  exit 1
fi
DIR="$(pwd)"

if [ "$UPDATE" = "1" ]; then
  echo "Downloading the newest version..."
  BASE="https://raw.githubusercontent.com/jansiewillie280457/wildlife-sorter/${WS_REF:-main}"
  for f in wildlife_sorter.py species.csv WildlifeSorter.applescript WildlifeLibrary.applescript make_app.sh "1 - Install (run once).command" "2 - Sort My Photos.command" "READ ME.txt"; do
    url="$BASE/$(printf '%s' "$f" | sed 's/ /%20/g; s/(/%28/g; s/)/%29/g')"
    curl -fsSL "$url" -o "$f.new" && mv "$f.new" "$f" || { rm -f "$f.new"; echo "  could not update $f"; }
  done
  chmod +x ./*.command make_app.sh 2>/dev/null
fi

ESCAPED_DIR=$(printf '%s' "$DIR" | sed 's/\\/\\\\/g; s/"/\\"/g; s/[&|]/\\&/g')
sed "s|__PROGRAM_FOLDER__|$ESCAPED_DIR|" WildlifeSorter.applescript > "$TMPDIR/WildlifeSorter.applescript"
APP="$HOME/Desktop/Wildlife Sorter.app"
NEWAPP="$TMPDIR/Wildlife Sorter.app"
rm -rf "$NEWAPP"
# An older Wildlife Sorter window that is still open (or hanging) is closed first. Sorting that is
# busy carries on - it runs by itself, not in the app.
pkill -9 -f "Wildlife Sorter.app/Contents/MacOS/" 2>/dev/null
if osacompile -o "$NEWAPP" "$TMPDIR/WildlifeSorter.applescript"; then
  rm -rf "$APP" && mv "$NEWAPP" "$APP"
  echo
  echo "=== Done! The 'Wildlife Sorter' app is now on your Desktop. ==="
  echo "Drag a folder of photos onto it, or double-click it to choose a folder."
  # second app: opens the library window (Check me, Find photos, Species list)
  if [ -f WildlifeLibrary.applescript ]; then
    sed "s|__PROGRAM_FOLDER__|$ESCAPED_DIR|" WildlifeLibrary.applescript > "$TMPDIR/WildlifeLibrary.applescript"
    LAPP="$HOME/Desktop/My Wildlife Photos.app"
    rm -rf "$TMPDIR/My Wildlife Photos.app"
    if osacompile -o "$TMPDIR/My Wildlife Photos.app" "$TMPDIR/WildlifeLibrary.applescript"; then
      rm -rf "$LAPP" && mv "$TMPDIR/My Wildlife Photos.app" "$LAPP"
      echo "And 'My Wildlife Photos' opens your library: check photos, find photos, species list."
    fi
  fi
  echo "(Keep this folder where it is: $DIR)"
  open -R "$APP"
else
  echo "Could not make the new app (your old app is still on the Desktop) - please send Claude a screenshot of this window."
fi
