-- Wildlife Sorter app (v5). Built by make_app.sh, which fills in the program folder below.
-- The app only hands the dropped folders to the program and closes at once: no window stays
-- open while it sorts, so it never gets in the way of other work. Drop more folders any time.
-- Double-click the app while it sorts to see how far it is, or to stop it.
-- All questions and the last window come from the program itself (automatic update).
property programFolder : "__PROGRAM_FOLDER__"

on run
	-- v5: the start screen (Sort photos / My sorted photos) comes from the program itself.
	-- While it sorts, it shows how far it is, with Stop sorting and Start screen.
	try
		do shell script "cd " & quoted form of programFolder & " && B=https://raw.githubusercontent.com/jansiewillie280457/wildlife-sorter/main && for f in wildlife_sorter.py species.csv; do curl -fsS --max-time 20 \"$B/$f\" -o \"$f.new\" || { rm -f \"$f.new\"; continue; }; if [ \"$f\" = wildlife_sorter.py ] && ! venv/bin/python -m py_compile \"$f.new\"; then rm -f \"$f.new\"; continue; fi; mv \"$f.new\" \"$f\"; done; true"
	end try
	do shell script "cd " & quoted form of programFolder & " && nohup venv/bin/python wildlife_sorter.py --home >> _home_output.txt 2>&1 < /dev/null &"
end run

on open droppedItems
	startProgram(droppedItems)
end open

on isBusy()
	-- [.] keeps pgrep from finding this very command
	return (do shell script "pgrep -f 'wildlife_sorter[.]py --app2' > /dev/null && echo yes || echo no") is "yes"
end isBusy

on startProgram(itemList)
	set folderArgs to ""
	repeat with f in itemList
		set p to POSIX path of f
		if p ends with "/" and length of p > 1 then set p to text 1 thru -2 of p
		set folderArgs to folderArgs & " " & quoted form of p
	end repeat
	set statusFile to programFolder & "/_run_status.txt"
	set outFile to programFolder & "/_program_output.txt"
	if not isBusy() then
		-- Quietly fetch the newest program from GitHub (skipped when offline)
		try
			do shell script "cd " & quoted form of programFolder & " && B=https://raw.githubusercontent.com/jansiewillie280457/wildlife-sorter/main && for f in wildlife_sorter.py species.csv; do curl -fsS --max-time 20 \"$B/$f\" -o \"$f.new\" || { rm -f \"$f.new\"; continue; }; if [ \"$f\" = wildlife_sorter.py ] && ! venv/bin/python -m py_compile \"$f.new\"; then rm -f \"$f.new\"; continue; fi; mv \"$f.new\" \"$f\"; done; true"
		end try
		do shell script "rm -f " & quoted form of statusFile & "; : > " & quoted form of outFile
	end if
	-- Busy or not: the program sorts it now, or (when busy) asks the questions and adds it to the list
	do shell script "cd " & quoted form of programFolder & " && nohup venv/bin/python wildlife_sorter.py --app2 " & quoted form of statusFile & folderArgs & " >> " & quoted form of outFile & " 2>&1 < /dev/null &"
end startProgram

on showProgress()
	set statusText to do shell script "cat " & quoted form of (programFolder & "/_run_status.txt") & " 2>/dev/null || true"
	set msg to "Wildlife Sorter is busy."
	set w to words of statusText
	if (count of w) ≥ 3 and item 1 of w is "RUN" then
		set msg to "Wildlife Sorter is sorting:" & return & return & item 2 of w & " of " & item 3 of w & " photos done."
		if (count of w) ≥ 5 then set msg to msg & return & "About " & item 4 of w & " " & item 5 of w & " left."
	else if (count of w) > 0 and item 1 of w is "LOADING" then
		set msg to "Wildlife Sorter is starting the AI..."
	else if (count of w) > 0 and item 1 of w is "FINDING" then
		set msg to "Wildlife Sorter is looking for photos..."
	end if
	set msg to msg & return & return & "You can carry on working, and drop more folders on Wildlife Sorter any time."
	try
		set btn to button returned of (display dialog msg buttons {"Stop sorting", "OK"} default button "OK" with title "Wildlife Sorter")
	on error
		return
	end try
	if btn is "Stop sorting" then
		try
			set sure to button returned of (display dialog "Stop sorting?" & return & return & "Nothing is lost - drop the folders on Wildlife Sorter again later and it carries on where it stopped." buttons {"Keep sorting", "Stop"} default button "Keep sorting" with title "Wildlife Sorter")
		on error
			return
		end try
		if sure is "Stop" then do shell script "pkill -TERM -f 'wildlife_sorter[.]py --app2' || true"
	end if
end showProgress
