#!/bin/bash
# Double-click to sort photos. You can close this window to stop; running it again carries on.
cd "$(dirname "$0")" || exit 1

stop() {
  echo
  echo "$1"
  osascript -e "display dialog \"$1\" buttons {\"OK\"} default button \"OK\" with title \"Wildlife Sorter\"" >/dev/null 2>&1
  read -r -p "Press Enter to close"
  exit 1
}

echo "=== Wildlife Sorter ==="
[ -x venv/bin/python ] || stop "Please run '1 - Install (run once)' first."

echo "Step 1/3: choose the folder with photos (look for a window - it may be behind this one)..."
SRC=$(osascript -e 'POSIX path of (choose folder with prompt "1/3  Choose the folder with the photos to sort (subfolders are included)")' 2>&1) \
  || stop "No photo folder chosen, so nothing was done. ($SRC)"
echo "   Photos: $SRC"

echo "Step 2/3: choose where the species folders should go..."
DST=$(osascript -e 'POSIX path of (choose folder with prompt "2/3  Choose (or make with New Folder) an empty folder where the species folders should go")' 2>&1) \
  || stop "No output folder chosen, so nothing was done. ($DST)"
echo "   Sorted copies go to: $DST"
[ "$SRC" = "$DST" ] && stop "Please choose a different (empty) folder for the sorted copies."

MODE=$(osascript -e 'button returned of (display dialog "3/3  What should happen?\n\nTest 200 photos: a quick trial so you can check accuracy.\nSort all: does every photo (you can stop and carry on later).\n\nYour originals are never moved - sorted COPIES go into the species folders." buttons {"Cancel", "Test 200 photos", "Sort all"} default button "Test 200 photos")' 2>&1) \
  || stop "Cancelled, nothing was done."

TAG=$(osascript -e 'button returned of (display dialog "Also add the species keywords (e.g. LEOPARD) to your ORIGINAL photos?\n\nThe sorted copies always get keywords. Say Yes if you want to search your originals by species in Lightroom or Finder." buttons {"No", "Yes"} default button "No")' 2>&1) \
  || TAG="No"

ARGS=()
[ "$MODE" = "Test 200 photos" ] && ARGS+=(--limit 200)
[ "$TAG" = "Yes" ] && ARGS+=(--tag-originals)

echo "Starting ($MODE, keywords on originals: $TAG)..."
echo
if caffeinate -i venv/bin/python wildlife_sorter.py "$SRC" "$DST" "${ARGS[@]}"; then
  osascript -e 'display notification "Finished sorting photos" with title "Wildlife Sorter" sound name "Glass"'
  open "$DST"
else
  echo
  echo "Something went wrong - please take a screenshot of this window and send it to Claude."
fi
read -r -p "Press Enter to close"
