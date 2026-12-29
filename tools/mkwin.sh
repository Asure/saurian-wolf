#!/bin/bash
# Assemble the Windows build kit (no ROMs): tools/mkwin.sh DEST
# Needs mingw-w64, ~/Projects/gsplnk (gsp-modern) and MAME_SRC.
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
DEST=${1:?usage: tools/mkwin.sh DEST}
GSP=${GSPDIR:-$HOME/Projects/gsplnk}
MAME=${MAME_SRC:-$HOME/Projects/mame-0287/src}
CC=x86_64-w64-mingw32-gcc CXX=x86_64-w64-mingw32-g++
mkdir -p "$DEST"/{bin/licenses,tools/dasm34010,wolf,roms}
FLAGS="-O2 -std=gnu11 -static -s -w"
$CC $FLAGS -o "$DEST/bin/gsplnk.exe" "$GSP"/src/*.c
$CC $FLAGS -o "$DEST/bin/gspa.exe" "$GSP"/src/gspa/*.c
$CXX -std=c++20 -O1 -static -s -I "$ROOT/tools/dasm34010" -I "$MAME/lib/util" -I "$MAME/osd" \
	-I "$MAME/devices/cpu/tms34010" "$ROOT/tools/dasm34010/main.cpp" \
	"$MAME/devices/cpu/tms34010/34010dsm.cpp" "$MAME/lib/util/disasmintf.cpp" \
	"$MAME/lib/util/strformat.cpp" -o "$DEST/bin/dasm34010.exe"
# GPL programs travel with their source; the disassembler is MAME's (BSD-3-Clause)
cp "$GSP/LICENSE" "$DEST/bin/licenses/gsp-modern-GPL2.txt"
rm -rf "$DEST/bin/licenses/gsp-modern-src"; mkdir "$DEST/bin/licenses/gsp-modern-src"
cp -r "$GSP/src" "$GSP/Makefile" "$GSP/README.md" "$DEST/bin/licenses/gsp-modern-src/"
{ echo "dasm34010.exe contains MAME source files (https://github.com/mamedev/mame):"
  head -4 "$MAME/devices/cpu/tms34010/34010dsm.cpp"; echo
  sed "s/<YEAR> <COPYRIGHT HOLDER>/(c) the MAME authors named above/" "$MAME/../docs/legal/BSD-3-Clause" 2>/dev/null || true; } > "$DEST/bin/licenses/mame-BSD3.txt"
cp "$ROOT"/tools/{build.py,romsets.py,games.py} "$DEST/tools/"
cp "$ROOT"/tools/dasm34010/{main.cpp,emu.h} "$DEST/tools/dasm34010/"
cp "$ROOT"/wolf/{port.asm,test.asm,font.inc,equ.inc} "$DEST/wolf/"
# our DCS sound ROMs, where they have been built (tools/sound/)
for g in strkforc saurnfrnt; do
	d=$ROOT/build/sound/dcs; [ $g = strkforc ] || d=$ROOT/build/sound/$g/dcs
	[ -f "$d/U5.ROM" ] || d=$ROOT/sound/$g
	[ -f "$d/U5.ROM" ] && mkdir -p "$DEST/sound/$g" && cp "$d"/U{2,3,4,5}.ROM "$DEST/sound/$g/"
done
cp "$ROOT/build.bat" "$DEST/"			# already CRLF
sed 's/$/\r/' "$ROOT/tools/windows/README.txt" > "$DEST/README.txt"
echo "Put your ROM zips here, then run build.bat in the folder above." | sed 's/$/\r/' > "$DEST/roms/put-your-roms-here.txt"
echo "$DEST"
