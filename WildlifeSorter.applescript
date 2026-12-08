-- Wildlife Sorter app (v5). Built by make_app.sh, which fills in the program folder below.
-- The app only hands the dropped folders to the program and closes at once: no window stays
-- open while it sorts, so it never gets in the way of other work. Drop more folders any time.
-- Double-click the app while it sorts to see how far it is, or to stop it.
-- All questions and the last window come from the program itself (automatic update).
property programFolder : "__PROGRAM_FOLDER__"

on run
	-- v5: the start screen (Sort photos / My sorted photos) comes from the program itself.
	-- Everything runs in the background, so the app closes at once and never shows a busy circle,
	-- even while the Mac is working hard on sorting. No update while it sorts.
	do shell script "cd " & quoted form of programFolder & " && ( if ! pgrep -f '^[^ ]*[Pp]ython[^ ]* wildlife_sorter[.]py --app2' > /dev/null; then B=https://raw.githubusercontent.com/jansiewillie280457/wildlife-sorter/main; for f in wildlife_sorter.py species.csv; do curl -fsS --max-time 20 \"$B/$f\" -o \"$f.new\" || { rm -f \"$f.new\"; continue; }; if [ \"$f\" = wildlife_sorter.py ] && ! venv/bin/python -m py_compile \"$f.new\"; then rm -f \"$f.new\"; continue; fi; mv \"$f.new\" \"$f\"; done; fi; exec venv/bin/python wildlife_sorter.py --home ) >> _home_output.txt 2>&1 < /dev/null &"
end run

on open droppedItems
	set folderArgs to ""
	repeat with f in droppedItems
		set p to POSIX path of f
		if p ends with "/" and length of p > 1 then set p to text 1 thru -2 of p
		set folderArgs to folderArgs & " " & quoted form of p
	end repeat
	-- Busy or not: the program sorts it now, or (when busy) adds it to the list. All in the background.
	do shell script "cd " & quoted form of programFolder & " && ( if ! pgrep -f '^[^ ]*[Pp]ython[^ ]* wildlife_sorter[.]py --app2' > /dev/null; then B=https://raw.githubusercontent.com/jansiewillie280457/wildlife-sorter/main; for f in wildlife_sorter.py species.csv; do curl -fsS --max-time 20 \"$B/$f\" -o \"$f.new\" || { rm -f \"$f.new\"; continue; }; if [ \"$f\" = wildlife_sorter.py ] && ! venv/bin/python -m py_compile \"$f.new\"; then rm -f \"$f.new\"; continue; fi; mv \"$f.new\" \"$f\"; done; rm -f _run_status.txt; : > _program_output.txt; fi; exec venv/bin/python wildlife_sorter.py --app2 \"$PWD/_run_status.txt\"" & folderArgs & " ) >> _program_output.txt 2>&1 < /dev/null &"
end open
