# Wildlife Sorter


Sorts your wildlife photos into species folders and adds species keywords
(LEOPARD, BIRD, ...). Runs entirely on your Mac - nothing is uploaded.

## First time
0. Download: click the green **Code** button > **Download ZIP**, then unzip it.
   If macOS blocks the files: System Settings > Privacy & Security > Open Anyway.
1. Double-click "1 - Install (run once).command".
   If the Mac says it can't be opened: right-click it > Open > Open.
   It downloads about 3 GB in total, so use a good internet connection.

## Every time
2. Double-click "2 - Sort My Photos.command" and answer the questions:
   - the folder with photos (all subfolders are included)
   - where the species folders should go (an empty folder on the external drive)
   - "Test 200 photos" first, then "Sort all"

## What you get
   Mammals/Leopard/...      Birds/Lilac-breasted Roller/...
   _Check me/<best guess>/  the AI was not sure - have a quick look at these
   _No animal/              landscapes, cars, people
   _sorting_log.csv         every photo with the AI's top 3 guesses (opens in Excel/Numbers)

## Good to know
- Your originals are never moved or changed (unless you say Yes to keywords on originals).
- Copies take extra disk space, as much as the photos themselves.
- You can close the window any time. Run it again with the same folders and it carries on.
- Wrong animal? Just drag the photo to the right folder.
- Missing an animal? Add a line to species.csv (group,common name,scientific name).
- Lightroom: after tagging originals, select the photos > Metadata > Read Metadata from Files.
