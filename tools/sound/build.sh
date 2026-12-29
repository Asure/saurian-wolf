#!/bin/bash
# Build the DCS sound ROMs U2-U5 (dosbox-x) from build/sound/rip (rip.py) into
# build/sound/dcs; tools/build.py then packs them into mk3.zip.
#   tools/sound/build.sh         compress what changed with HENRY, split, link
#   tools/sound/build.sh all     compress everything again
#   tools/sound/build.sh link    split and link only (playlist or .DEF changes)
# The DOS tools are third party and not in git: HENRY.EXE, PLBUILD.EXE,
# VIDEOT6.BIN, the event definitions and DOS4GW.EXE are copied from carn-wolf
# (TOOLS, default ~/Projects/carn-wolf/DCS, DOS4GW from ../DCS2).
SRC=$(cd "$(dirname "$0")" && pwd)
case ${GAME:-strkforc} in strkforc) OUT=$SRC/../../build/sound/dcs ;; *) OUT=$SRC/../../build/sound/$GAME/dcs ;; esac
mkdir -p "$OUT/SNDS" && cd "$OUT" || exit 1
TOOLS=${TOOLS:-$HOME/Projects/carn-wolf/DCS}
for f in HENRY.EXE PLBUILD.EXE VIDEOT6.BIN; do [ -f $f ] || cp "$TOOLS/$f" . || exit 1; done

[ -f SF.EVD ] || cp "$TOOLS/CARN.evd" SF.EVD || exit 1
[ -f DOS4GW.EXE ] || cp "$TOOLS/../DCS2/DOS4GW.EXE" . || exit 1
cp "$SRC/SF.DEF" . || exit 1
command -v dosbox-x >/dev/null || { echo "needs dosbox-x"; exit 1; }

dos() {	# run DOS command lines in this folder
	local conf; conf=$(mktemp)
	{ printf '[cpu]\ncore=dynamic\ncycles=max\n[autoexec]\nmount c "%s"\nc:\n' "$PWD"
	  printf '%s\n' 'path=Z:\;C:\' "$@" exit; } > "$conf"
	SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy timeout 1800 \
		dosbox-x -conf "$conf" -silent -nopromptfolder -exit >/dev/null 2>&1
	rm -f "$conf"
}

py() { python3 -c 'import numpy, scipy' 2>/dev/null && python3 "$@" || uv run --with numpy --with scipy python "$@"; }

[ "$1" = all ] && rm -f SNDS/done.json
py "$SRC/gen.py" || exit 1		# playlist, samples, SNDS/go.bat
if [ "$1" != link ]; then
	if grep -q '^HENRY' SNDS/go.bat; then
		dos 'cd SNDS' 'call go.bat > HENRY.LOG'
	fi
fi
# PLBUILD packs U3-U5 its own way: if it cannot, give it more (or less) slack
for margin in 2048 8192 512 16384 32768; do
	py "$SRC/gen.py" --msk $margin || exit 1
	rm -f U?.ROM SF.LOC SF.LST PLBUILD.LOG 'PLTEMP.$$$' 'RLTEMP.$$$'
	dos 'plbuild -m sf > PLBUILD.LOG'
	rm -f 'PLTEMP.$$$' 'RLTEMP.$$$'
	# on failure PLBUILD only writes the reason to the log and listing
	[ -f SF.LOC ] && ! grep -qi error PLBUILD.LOG && break
	grep -i error PLBUILD.LOG
done
if grep -qi error PLBUILD.LOG || [ ! -f SF.LOC ]; then
	echo "PLBUILD failed"; exit 1
fi
# PLBUILD writes no ROM it has nothing for: the board's set still needs four
[ -f U5.ROM ] || head -c 1048576 /dev/zero | tr '\0' '\377' > U5.ROM
# the builder's own account of the space left in each ROM
tr -d '\r' < SF.LST | sed -n '/^ROM Table/,/^Sound Call Table/p' | grep '^U[0-9]'
