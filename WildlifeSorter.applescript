-- Wildlife Sorter app (v2). Built by make_app.sh, which fills in the program folder below.
-- The app only passes the dropped folders to the program; all questions are asked by the
-- program itself, so improvements arrive with the automatic update.
property programFolder : "__PROGRAM_FOLDER__"

on run
	try
		set picked to choose folder with prompt "Choose a folder of photos to sort - or a sorted folder (\"... - Sorted\") to merge into your Wildlife Library" with multiple selections allowed
	on error
		return
	end try
	startProgram(picked)
end run

on open droppedItems
	startProgram(droppedItems)
end open

on startProgram(itemList)
	set folderArgs to ""
	repeat with f in itemList
		set p to POSIX path of f
		if p ends with "/" and length of p > 1 then set p to text 1 thru -2 of p
		set folderArgs to folderArgs & " " & quoted form of p
	end repeat

	-- Quietly fetch the newest program from GitHub (skipped when offline)
	try
		do shell script "cd " & quoted form of programFolder & " && B=https://raw.githubusercontent.com/jansiewillie280457/wildlife-sorter/main && for f in wildlife_sorter.py species.csv; do curl -fsS --max-time 20 \"$B/$f\" -o \"$f.new\" || { rm -f \"$f.new\"; continue; }; if [ \"$f\" = wildlife_sorter.py ] && ! venv/bin/python -m py_compile \"$f.new\"; then rm -f \"$f.new\"; continue; fi; mv \"$f.new\" \"$f\"; done; true"
	end try

	set statusFile to programFolder & "/_run_status.txt"
	set outFile to programFolder & "/_program_output.txt"
	do shell script "rm -f " & quoted form of statusFile
	set pid to do shell script "cd " & quoted form of programFolder & " && nohup venv/bin/python wildlife_sorter.py --app " & quoted form of statusFile & folderArgs & " > " & quoted form of outFile & " 2>&1 < /dev/null & echo $!"
	do shell script "nohup caffeinate -i -w " & pid & " > /dev/null 2>&1 &"

	set progress description to "Wildlife Sorter"
	set progress additional description to "Starting..."
	set progress total steps to -1
	set progress completed steps to 0
	set finalText to ""
	try
		repeat
			delay 1
			set statusText to do shell script "cat " & quoted form of statusFile & " 2>/dev/null || true"
			if statusText starts with "FINISHED" then
				set finalText to statusText
				exit repeat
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
					set progress additional description to (n as text) & " of " & (total as text) & " photos" & extraText
				end if
			end if
			if (do shell script "kill -0 " & pid & " 2>/dev/null && echo yes || echo no") is "no" then
				delay 1
				set statusText to do shell script "cat " & quoted form of statusFile & " 2>/dev/null || true"
				if statusText starts with "FINISHED" then set finalText to statusText
				exit repeat
			end if
		end repeat
	on error number -128
		do shell script "kill " & pid & " 2>/dev/null || true"
		display dialog "Stopped. Nothing is lost." & return & return & "Drop the folder on Wildlife Sorter again to carry on where it stopped." buttons {"OK"} default button "OK" with title "Wildlife Sorter"
		return
	end try

	if finalText is "" then
		set lastLines to do shell script "tail -n 15 " & quoted form of outFile & " 2>/dev/null || true"
		display dialog "Something went wrong. Please send Claude a screenshot of this message:" & return & return & lastLines buttons {"OK"} default button "OK" with title "Wildlife Sorter" with icon stop
		return
	end if

	-- last line "OPEN <folder>" says which folder to offer
	set openPath to ""
	set shownLines to {}
	repeat with oneLine in paragraphs 2 thru -1 of finalText
		set lineText to contents of oneLine
		if lineText starts with "OPEN " then
			set openPath to text 6 thru -1 of lineText
		else
			set end of shownLines to lineText
		end if
	end repeat
	set AppleScript's text item delimiters to linefeed
	set summaryText to shownLines as text
	set AppleScript's text item delimiters to ""
	do shell script "afplay /System/Library/Sounds/Glass.aiff > /dev/null 2>&1 &"
	if openPath is "" then
		display dialog "Finished!" & return & return & summaryText buttons {"Close"} default button "Close" with title "Wildlife Sorter"
	else
		set btn to button returned of (display dialog "Finished!" & return & return & summaryText buttons {"Close", "Open folder"} default button "Open folder" with title "Wildlife Sorter")
		if btn is "Open folder" then do shell script "open " & quoted form of openPath
	end if
end startProgram
