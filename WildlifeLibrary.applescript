-- "My Wildlife Photos" app: opens the Wildlife Library window (Check me, Find photos, Species list)
-- in the web browser. Built by make_app.sh, which fills in the program folder below.
property programFolder : "__PROGRAM_FOLDER__"

on run
	try
		do shell script "cd " & quoted form of programFolder & " && B=https://raw.githubusercontent.com/jansiewillie280457/wildlife-sorter/main && for f in wildlife_sorter.py species.csv; do curl -fsS --max-time 20 \"$B/$f\" -o \"$f.new\" || { rm -f \"$f.new\"; continue; }; if [ \"$f\" = wildlife_sorter.py ] && ! venv/bin/python -m py_compile \"$f.new\"; then rm -f \"$f.new\"; continue; fi; mv \"$f.new\" \"$f\"; done; true"
	end try
	do shell script "cd " & quoted form of programFolder & " && nohup venv/bin/python wildlife_sorter.py --viewer > _viewer_output.txt 2>&1 < /dev/null &"
end run
