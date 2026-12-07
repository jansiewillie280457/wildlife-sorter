-- Wildlife Sorter app (v3). Built by make_app.sh (as a stay-open app), which fills in the
-- program folder below. The app only hands the dropped folders to the program and is free again
-- at once, so more folders can be dropped while it sorts: they are added to the list.
-- All questions and the last window come from the program itself, so improvements arrive with
-- the automatic update.
property programFolder : "__PROGRAM_FOLDER__"
global lastDrop

on run
	set lastDrop to current date
	try
		set picked to choose folder with prompt "Choose a folder of photos to sort - or choose your Wildlife Library to check and find photos" with multiple selections allowed
	on error
		quit
		return
	end try
	startProgram(picked)
end run

on reopen
	-- clicked again while it is busy: nothing to do, the progress window is already there
end reopen

on open droppedItems
	startProgram(droppedItems)
end open

on isBusy()
	-- [.] keeps pgrep from finding this very command
	return (do shell script "pgrep -f 'wildlife_sorter[.]py --app2' > /dev/null && echo yes || echo no") is "yes"
end isBusy

on startProgram(itemList)
	set lastDrop to current date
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
		set progress description to "Wildlife Sorter"
		set progress additional description to "Starting..."
		set progress total steps to -1
		set progress completed steps to 0
	end if
	-- Busy or not: the program sorts it now, or (when busy) asks the questions and adds it to the list
	do shell script "cd " & quoted form of programFolder & " && nohup venv/bin/python wildlife_sorter.py --app2 " & quoted form of statusFile & folderArgs & " >> " & quoted form of outFile & " 2>&1 < /dev/null &"
end startProgram

on idle
	try
		try
			set sinceDrop to (current date) - lastDrop
		on error
			set sinceDrop to 999
		end try
		if not isBusy() then
			if sinceDrop > 5 then quit
			return 1
		end if
		set statusText to do shell script "cat " & quoted form of (programFolder & "/_run_status.txt") & " 2>/dev/null || true"
		set progress description to "Wildlife Sorter"
		if statusText starts with "FINISHED" then
			set progress total steps to 1
			set progress completed steps to 1
			set progress additional description to "Finished."
			return 1
		end if
		set w to words of statusText
		if (count of w) > 0 then
			set kindWord to item 1 of w
			if kindWord is "FINDING" then
				set progress additional description to "Looking for photos..."
			else if kindWord is "LOADING" then
				set progress additional description to "Starting the AI (the first time this can take several minutes)..."
			else if kindWord is "RUN" and (count of w) ≥ 3 then
				set n to (item 2 of w) as integer
				set total to (item 3 of w) as integer
				set progress total steps to total
				set progress completed steps to n
				set extraText to ""
				if (count of w) ≥ 5 then set extraText to "  -  about " & item 4 of w & " " & item 5 of w & " left"
				if (count of w) = 4 then set extraText to "  -  " & item 4 of w
				set progress additional description to (n as text) & " of " & (total as text) & " photos" & extraText & "   (drop more folders any time)"
			end if
		end if
	on error number -128
		quit
	end try
	return 1
end idle

on quit
	-- Stop button, Quit in the Dock, or Cmd-Q
	set statusText to ""
	try
		set statusText to do shell script "cat " & quoted form of (programFolder & "/_run_status.txt") & " 2>/dev/null || true"
	end try
	if isBusy() and statusText does not start with "FINISHED" then
		try
			set btn to button returned of (display dialog "Stop sorting?" & return & return & "Nothing is lost - drop the folders on Wildlife Sorter again later and it carries on where it stopped." buttons {"Keep sorting", "Stop"} default button "Keep sorting" with title "Wildlife Sorter")
		on error
			return
		end try
		if btn is "Keep sorting" then return
		do shell script "pkill -TERM -f 'wildlife_sorter[.]py --app2' || true"
	end if
	continue quit
end quit
