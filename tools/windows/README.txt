Strike Force / Saurian Front for the Midway Wolf unit
=====================================================

No game ROMs are included. You need your own:

  1. mk3.zip            Mortal Kombat 3 (the board's own set, MAME "mk3")
  2. strkforc.zip       Strike Force, rev 1        and/or
     saurnfrnt.zip      Saurian Front, prototype v5.0

Copy them into the "roms" folder, then run build.bat.  The first run downloads
Python from python.org; nothing is installed on your PC.  The builder checks
every ROM by CRC and asks which game to build.

Result:
  output\mk3.zip              Strike Force
  output\saurnfrnt\mk3.zip    Saurian Front

Run it in MAME with that folder as the ROM path, for example:
  mame mk3 -rompath C:\path\to\this\folder\output

Sound: the DCS sound ROMs made for the port are in the "sound" folder and the
build uses them.  Their audio was recorded from the original games.

Licences and source for the programs in bin\ are in bin\licenses.
