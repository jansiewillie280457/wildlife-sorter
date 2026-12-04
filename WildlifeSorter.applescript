-- Wildlife Sorter app. Built by make_app.sh, which fills in the program folder below.
property programFolder : "__PROGRAM_FOLDER__"

on run
	try
		set f to choose folder with prompt "Choose the folder with the photos to sort (subfolders are included)"
	on error
		return
	end try
	sortFolder(f)
end run

on open droppedItems
	repeat with f in droppedItems
		sortFolder(f)
	end repeat
end open

on sortFolder(f)
	set srcPath to POSIX path of f
	if srcPath ends with "/" and length of srcPath > 1 then set srcPath to text 1 thru -2 of srcPath
	if (do shell script "test -d " & quoted form of srcPath & " && echo yes || echo no") is "no" then
		display dialog "Please drop a FOLDER of photos onto Wildlife Sorter (not single photos)." buttons {"OK"} default button "OK" with title "Wildlife Sorter" with icon caution
		return
	end if
	set folderName to do shell script "basename " & quoted form of srcPath
	set parentPath to do shell script "dirname " & quoted form of srcPath
	if folderName ends with " - Sorted" then
		display dialog "This is already a sorted folder. Please drop the folder with your original photos." buttons {"OK"} default button "OK" with title "Wildlife Sorter"
		return
	end if
	set dstPath to parentPath & "/" & folderName & " - Sorted"

	set choiceMode to button returned of (display dialog "Sort the photos in  \"" & folderName & "\"?" & return & return & "Sorted copies go into a new folder next to it:" & return & "\"" & folderName & " - Sorted\"" & return & return & "Your original photos are not changed. You can stop at any time and drop the folder again later to carry on." buttons {"Cancel", "Test 200 photos", "Sort"} default button "Sort" cancel button "Cancel" with title "Wildlife Sorter")
	set extra to ""
	if choiceMode is "Test 200 photos" then set extra to " --limit 200"

	-- Sorted before? Offer to carry on or start again (the old result is kept, renamed).
	if (do shell script "test -f " & quoted form of (dstPath & "/_sorting_log.csv") & " && echo yes || echo no") is "yes" then
		set choiceAgain to button returned of (display dialog "This folder was sorted before." & return & return & "Carry on: only sort photos that were not done yet." & return & "Start again: sort everything again with the newest version (the old sorted folder is kept, renamed to \"(old)\")." buttons {"Cancel", "Start again", "Carry on"} default button "Carry on" cancel button "Cancel" with title "Wildlife Sorter")
		if choiceAgain is "Start again" then
			do shell script "D=" & quoted form of dstPath & "; N=\"$D (old)\"; i=2; while [ -e \"$N\" ]; do N=\"$D (old $i)\"; i=$((i+1)); done; mv \"$D\" \"$N\""
		end if
	end if

	-- Quietly fetch the newest program from GitHub (skipped when offline)
	try
		do shell script "cd " & quoted form of programFolder & " && B=https://raw.githubusercontent.com/jansiewillie280457/wildlife-sorter/main && for f in wildlife_sorter.py species.csv; do curl -fsS --max-time 15 \"$B/$f\" -o \"$f.new\" || { rm -f \"$f.new\"; continue; }; if [ \"$f\" = wildlife_sorter.py ] && ! venv/bin/python -m py_compile \"$f.new\"; then rm -f \"$f.new\"; continue; fi; mv \"$f.new\" \"$f\"; done; true"
	end try

	set statusFile to dstPath & "/_progress.txt"
	set outFile to dstPath & "/_program_output.txt"
	do shell script "mkdir -p " & quoted form of dstPath & "; rm -f " & quoted form of statusFile
	set pid to do shell script "cd " & quoted form of programFolder & " && HF_HUB_OFFLINE=1 nohup venv/bin/python wildlife_sorter.py " & quoted form of srcPath & " " & quoted form of dstPath & extra & " --status-file " & quoted form of statusFile & " > " & quoted form of outFile & " 2>&1 < /dev/null & echo $!"
	do shell script "nohup caffeinate -i -w " & pid & " > /dev/null 2>&1 &"

	set progress description to "Sorting \"" & folderName & "\""
	set progress additional description to "Looking for photos..."
	set progress total steps to -1
	set progress completed steps to 0
	set finalText to ""
	try
		repeat
			delay 1
			set statusText to do shell script "cat " & quoted form of statusFile & " 2>/dev/null || true"
			if statusText starts with "DONE" then
				set finalText to statusText
				exit repeat
			end if
			set w to words of statusText
			if (count of w) > 0 then
				set kindWord to item 1 of w
				if kindWord is "FINDING" then
					set progress additional description to "Looking for photos..."
				else if kindWord is "LOADING" then
					set progress additional description to "Starting the AI (about a minute)..."
				else if kindWord is "RUN" and (count of w) ≥ 3 then
					set n to (item 2 of w) as integer
					set total to (item 3 of w) as integer
					set progress total steps to total
					set progress completed steps to n
					set etaText to ""
					if (count of w) ≥ 5 then set etaText to "  -  about " & item 4 of w & " " & item 5 of w & " left"
					set progress additional description to (n as text) & " of " & (total as text) & " photos" & etaText
				end if
			end if
			if (do shell script "kill -0 " & pid & " 2>/dev/null && echo yes || echo no") is "no" then
				delay 1
				set statusText to do shell script "cat " & quoted form of statusFile & " 2>/dev/null || true"
				if statusText starts with "DONE" then set finalText to statusText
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

	set AppleScript's text item delimiters to linefeed
	set summaryText to (paragraphs 2 thru -1 of finalText) as text
	set AppleScript's text item delimiters to ""
	do shell script "afplay /System/Library/Sounds/Glass.aiff > /dev/null 2>&1 &"
	set btn to button returned of (display dialog "Finished!" & return & return & summaryText buttons {"Close", "Open sorted folder"} default button "Open sorted folder" with title "Wildlife Sorter")
	if btn is "Open sorted folder" then do shell script "open " & quoted form of dstPath
end sortFolder
