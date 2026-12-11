# Wildlife Sorter

Sorts your wildlife photos into species folders (Mammals/Leopard - Luiperd, Birds/Bateleur - Berghaan, ...)
and adds species keywords in English and Afrikaans (LEOPARD, LUIPERD, BIRD, ...). Runs entirely on your Mac - nothing is uploaded.

## How to use
**Drag a folder of photos onto the "Wildlife Sorter" app on your Desktop**, click **Sort**, done.
(Or double-click the app and choose a folder.)

Sorted copies go straight into **one Wildlife Library** (made next to the first folder you sort,
then remembered). Every animal has one folder, holding its photos from all years:

    Mammals/Leopard - Luiperd/...      Birds/Lilac-breasted Roller - Gewone Troupant/...
    _Check me/<best guess>/  the AI was not sure - have a quick look at these
    _No animal/              landscapes, cars, people
    _sorting_log.csv         every photo with the AI's top 3 guesses

- Your originals are never changed. The copies need as much free space as the photos.
- Press Stop any time; drop the same folder again later and it carries on.
- **While it sorts you can drop more folders on the app** (or one at a time, whenever you like): they are added to the list and sorted next. You can carry on with other work - no window stays open. Double-click the app to see how far it is, or to stop.
- Same file name from another year gets the year added, e.g. IMG_0001 (2007). RAW+JPG pairs stay together.
- Dropping a folder again: **Carry on** (only new photos) or **Sort again** (replace its earlier copies).
- Older "<year> - Sorted" folders: drop them on the app to merge them into the library.
- Missing an animal? Add a line to species.csv (group,common name,Afrikaans name,scientific name,regions - e.g. "Kruger Kgalagadi").

## The library window: Check me, Find photos, Species list
**Drop your Wildlife Library folder onto the Wildlife Sorter app** (or double-click the app and
choose the library; new installs also get a **My Wildlife Photos** app). A window opens in your
web browser - it runs on your Mac only:

- **Check me** - each unsure photo with the AI's 3 best guesses: click the right animal (or keys 1 2 3),
  type another name (English or Afrikaans), "No animal", skip, or delete the copy (goes to the Trash).
- **Find photos** - type an animal (English or Afrikaans, e.g. "spookvoel"), a year or a folder
  name: "luiperd 2009", "nossob". Click a photo to see it big, show it in Finder, or move it to the right animal.
- **Species list** - every species you have photographed, with the number of photos and the years.
- **Focus** - choose photos (an animal, a category, Check me, or ticked photos in Find photos); the program finds the animal and measures if *the animal* is sharp (a blurred background is fine). Blurriest first, with a close-up of the animal, so you can tick and delete the blurry ones. Scores are remembered in `_focus_scores.csv` in the library.

Folders that still have English-only names are renamed to "English - Afrikaans" once, the next time you sort.

## First-time install
1. Download: green **Code** button > **Download ZIP**, unzip, move the folder to your Desktop.
2. Double-click **"1 - Install (run once).command"** (if blocked: System Settings > Privacy & Security > Open Anyway).
   It downloads about 3 GB and then puts the **Wildlife Sorter** app on your Desktop.
3. Keep the program folder where it is - the app uses it.

## Update an existing install (puts the app on the Desktop)
Paste in Terminal:

    D="$(dirname "$(find ~/Desktop ~/Downloads ~/Documents -maxdepth 3 -type d -name venv 2>/dev/null | grep -i wildlife | head -1)")"; curl -fsSL https://raw.githubusercontent.com/jansiewillie280457/wildlife-sorter/main/make_app.sh | WS_DIR="$D" UPDATE=1 bash
