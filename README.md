# Wildlife Sorter

Sorts your wildlife photos into species folders (Mammals/Leopard, Birds/Bateleur, ...)
and adds species keywords (LEOPARD, BIRD, ...). Runs entirely on your Mac - nothing is uploaded.

## How to use
**Drag a folder of photos onto the "Wildlife Sorter" app on your Desktop**, click **Sort**, done.
(Or double-click the app and choose a folder.)

Sorted copies go straight into **one Wildlife Library** (made next to the first folder you sort,
then remembered). Every animal has one folder, holding its photos from all years:

    Mammals/Leopard/...      Birds/Lilac-breasted Roller/...
    _Check me/<best guess>/  the AI was not sure - have a quick look at these
    _No animal/              landscapes, cars, people
    _sorting_log.csv         every photo with the AI's top 3 guesses

- Your originals are never changed. The copies need as much free space as the photos.
- Press Stop any time; drop the same folder again later and it carries on.
- Same file name from another year gets the year added, e.g. IMG_0001 (2007). RAW+JPG pairs stay together.
- Dropping a folder again: **Carry on** (only new photos) or **Sort again** (replace its earlier copies).
- Older "<year> - Sorted" folders: drop them on the app to merge them into the library.
- Missing an animal? Add a line to species.csv (group,common name,scientific name,regions - e.g. "Kruger Kgalagadi").

## First-time install
1. Download: green **Code** button > **Download ZIP**, unzip, move the folder to your Desktop.
2. Double-click **"1 - Install (run once).command"** (if blocked: System Settings > Privacy & Security > Open Anyway).
   It downloads about 3 GB and then puts the **Wildlife Sorter** app on your Desktop.
3. Keep the program folder where it is - the app uses it.

## Update an existing install (puts the app on the Desktop)
Paste in Terminal:

    D="$(dirname "$(find ~/Desktop ~/Downloads ~/Documents -maxdepth 3 -type d -name venv 2>/dev/null | grep -i wildlife | head -1)")"; curl -fsSL https://raw.githubusercontent.com/jansiewillie280457/wildlife-sorter/main/make_app.sh | WS_DIR="$D" UPDATE=1 bash
