#!/bin/bash
# Run the built port under hwmame's Wolf board match (mk2hw).
#   tools/run.sh [frames]      snapshots and run.log land in build/run/
# STOCK_EMU=1 runs without the board match.  Extra mk2hw options: EMUOPTS.
# ROMS=output/saurnfrnt runs the prototype build.
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
MK2HW=${MK2HW:-$HOME/Projects/mame-0287/mk2hw}
SOAK=${SOAK:-$HOME/Projects/carn-wolf/tests/soak/soak.env}
[ -n "$STOCK_EMU" ] || . "$SOAK"
[ -z "$PCPROF" ] || export MK2HW_PCPROF=$PCPROF
D=$ROOT/build/run
rm -rf "$D"; mkdir -p "$D"
cd "$D"
# no windows: SDL draws to a dummy driver (as the carn-wolf tests do)
export SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy
RUN_FRAMES=${1:-6000} RUN_LOG=$D/run.log timeout 900 "$MK2HW" mk3 -rompath "${ROMS:-$ROOT/output}" \
	-video none -sound none -nothrottle -skip_gameinfo \
	-nvram_directory "$D/nvram" -cfg_directory "$D/cfg" -snapshot_directory "$D/snap" \
	-autoboot_delay 0 -autoboot_script "${SCRIPT:-$ROOT/tools/play.lua}" $EMUOPTS >mame.out 2>&1 || true
cat run.log 2>/dev/null
grep -v "^ALSA" mame.out | tail -${TAILN:-25}
