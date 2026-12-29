# Saurian-Front Reverse Engineering Findings

Y-Unit arcade game. Raw disassembly: `ASM/game.asm` (92,782 lines).
Reference files from Total Carnage (`carn-wolf/good/`) used throughout.

---

## ROM / Address Space Layout

- Code lives in the `FFE00000`–`FFFF4FFF` range (ROM mapped high)
- Local RAM in `FFFC0000` range
- Reset vector / POWERON entry at `FFFF4DE0` (sparse area, surrounded by `FFFF` fill)

---

## Reset Vector

| Address    | Line  | Notes |
|------------|-------|-------|
| `FFFF4DE0` | 89937 | `JA FFE2C2D0h` — single instruction, jumps to POWERON_INIT |

---

## Boot Sequence

### POWERON_INIT — `FFE2C2D0` (line 7710)

Cold/warm boot detection and full hardware initialization.

1. `DINT` — disable interrupts
2. `SETF 10h,1,0` / `SETF 20h,1,1` — set 16-bit and 32-bit field modes
3. Read `@10A3D50h` — check for warm-boot magic value `5AE37649h`
   - **JRNE → `FFE2C570h`** — cold boot path (full RAM clear + hardware init)
   - Match = warm boot, continue to abbreviated init
4. Cold boot writes magic `5AE37649h` to `@10A3D50h` at `FFE2C880`
5. Sets stack: `MOVI 10FFFF0h, SP`
6. Reads `@C0000110h` (interrupt control), masks bits, writes back, then `EINT`
7. Reads `@1C00000h` (SWITCH input register) — seeds input history buffers at
   `@10A42D0h`, `@10A42F0h`, `@10A4290h`
8. Calls `FFE2DD00h` — INITIO: writes hardware register init table
9. `EXGPC A14` with `FFE2ED00h` — installs interrupt vector
10. Calls `FFE14600h`, `FFE14720h` — further hardware/display init
11. Falls through to MAIN_LOOP at `FFE2CDE0`

---

## Main Game Loop

### MAIN_LOOP — `FFE2CDE0` (line 7816)

Runs forever after boot. Eight subsystems called per frame:

| # | Address      | Call type | Role |
|---|--------------|-----------|------|
| 1 | `FFE2CFA0h`  | CALLR     | Callback hook dispatcher (one-shot fn pointer) |
| 2 | `FFE05170h`  | CALLA     | Process scheduler tick (MPROC run queue) |
| 3 | `FFE0C9A0h`  | CALLA     | Object list / display update |
| 4 | `FFE13AF0h`  | CALLA     | Unknown subsystem |
| 5 | `FFE2D810h`  | CALLR     | Sub-frame sound board timer |
| 6 | `FFE2D9F0h`  | CALLR     | SOUND_TICK |
| 7 | `FFE2D040h`  | CALLR     | Frame counter (60 Hz, resets at 3Ch = 60) |
| 8 | `FFE2D600h`  | CALLR     | Frame sync / VSYNC wait |

`MOVI 1000000h, A13` is set between calls 1 and 2 — likely a frame-sync sentinel.
Loop jumps back to `FFE2CDE0` unconditionally.

#### Subsystem details

**FFE2CFA0h — Callback hook dispatcher** (line 7828)
- Reads fn pointer from `@10C88C0h`
- If non-zero: calls it (`CALL A0`), then clears `@10C88C0h`
- Used for one-shot deferred callbacks

**FFE2D040h — Frame counter** (line 7834)
- Increments `@10A3D30h`
- When it reaches `3Ch` (60), resets to 0 and calls `FFE2FA60h` (game logic tick)
- Also sets `@10C8800h` = `1010h`, `@10C8820h` = `100Fh`

**FFE2D600h — Frame sync / VSYNC wait** (line 7879)
- Reads `@1071DD0h`; if zero, loads `114h` into A1, reads `@C00001D0h` (HCOUNT),
  subtracts, loops until scanline position reached
- Multiplies via `MPYU` — computes timing offset
- Synchronizes main loop to display scanline

**FFE2D810h — Sub-frame sound board timer** (line 7899)
- Increments `@10A3CA0h`, wraps at `14h` (20)
- On wrap: reads sound mask `@10C87B0h`, ORs with table entry, writes to `@1F00000h`
  (sound data port), XORs to write complement — two-phase toggle

**FFE2D9F0h — SOUND_TICK** (line 7914)
- Saves A0–A3
- Increments `@10A3CB0h`, wraps at `8`
- On wrap: iterates table at `FFE2DCA0h`, reads entries, ORs with `@10C87B0h`,
  writes to `@1F00000h` and complement — drives sound board data lines

---

## Display Interrupt Handler (DIRQ)

### `FFE00000` (line 1)

- Entry: saves B14, loads `1A800A0h` into B14 (display output buffer pointer)
- Copies words from `[B13]` (DMA source, pre-decrement) to `[B14]` (pre-decrement)
- Loop terminates when `B13 == B12` (endpoint sentinel)
- Sets field size 1-bit (`SETF 1h,0,0`), clears B14
- Writes `0` to `@C0000111h` — interrupt acknowledge
- Restores B14, `RETI`

Calls input processing indirectly — from session analysis, input scanner runs
in this ISR context (DIRQ equivalent). Input processing subsystem is at
`FFE304C0h`, which calls the actual scanner at `FFE3BD60h`.

---

## Sprite / Graphics Engine

### SPRITE_XFORM — `FFE00140` (line 23)

- A0 = object pointer
- Loads transform fields from `A0+100h` (A9, A11, A12 via MMFM)
- Loads screen X position from `A0+B0h` into A10, shifts left 16
- Loads field size from `A0+90h` into A2
- Applies coordinate transform using B4, B5, B6 (passed in by caller)
- Uses `JUMP B5` for indirect dispatch (caller-supplied transform hook)

---

## Process System (MPROC)

### MPROC_ALLOC — `FFE046A0` (line 792)

Williams MPROC process allocator. Checks process pointer in A0 against table:

- Base address: `10067D0h`
- Max address:  `1055C90h`
- Stride:       `3A0h` (928 bytes per process slot)

Three validity checks; each failure spawns a process via `GETPC B7 / JA FFE2E680h`.

### System Reset Handler / Process Init — `FFE2E680` (line 8084)

- `DINT`, `SETF` — standard entry sequence
- Installs interrupt vector: `MOVI FFE2ED00h, A14` / `EXGPC A14`
- Reads game mode from `@10C8920h`
- Conditional init paths based on game mode value

This is the target of all `GETPC B7 / JA` spawns from MPROC_ALLOC and appears to
be the root process handler (equivalent to Williams `RESET` proc).

---

## Input System

### Architecture

Saurian-front uses **direct BTST dispatch** rather than Total Carnage's SWTAB table.

- SWITCH register: `@1C00030h` (16-bit, word read) — player inputs
- Second input port: `@1C00060h`
- Input history seeded during boot with current SWITCH state:
  `@10A42D0h`, `@10A42F0h`, `@10A4290h`, `@10A42B0h`

### Input Processing Call Chain

Called from DIRQ context each frame:

```
DIRQ (FFE00000)
  └─ FFE304C0h  (input subsystem entry)
       └─ FFE3BD60h  (input scanner / BTST dispatch)
```

- Reads SWITCH, compares to previous frame, detects edges
- Uses BTST on individual bits for button-hold timers and callback scheduling
- No SWTAB: no falling-edge process spawning like Total Carnage SWSCAN/UNSTACK

---

## Hardware Register Map (confirmed accesses)

| Address        | Width | Purpose |
|----------------|-------|---------|
| `1C00000h`     | 32-bit | Y-Unit base / SWITCH seed read at boot |
| `1C00030h`     | 16-bit | SWITCH input register (player buttons) |
| `1C00060h`     | 16-bit | Second input port |
| `1A80000h`     | 16-bit | DMA / display register |
| `1A800A0h`     | —      | Display output buffer base (DIRQ write target) |
| `1E00000h`     | 16-bit | Written FFFFh during init |
| `1F00000h`     | 16-bit | Sound board data port |
| `C0000110h`    | 16-bit | Interrupt control register (INTCTL) |
| `C0000111h`    | 16-bit | Interrupt acknowledge (written 0 in DIRQ) |
| `C00001C0h`    | 16-bit | Read during init (game mode / DIP?) |
| `C00001D0h`    | 16-bit | HCOUNT — horizontal scan counter |

---

## Key RAM Locations

| Address       | Purpose |
|---------------|---------|
| `10A3D50h`    | Warm-boot magic (`5AE37649h`) |
| `10A3D30h`    | 60 Hz frame counter (0–3Ch) |
| `10A3CB0h`    | Sound tick counter (0–7) |
| `10A3CA0h`    | Sub-frame sound timer (0–14h) |
| `10C87B0h`    | Sound channel mask |
| `10C88C0h`    | One-shot callback hook pointer |
| `10C8800h`    | Display/timing register (set 1010h each frame) |
| `10C8920h`    | Game mode / boot mode selector |
| `10A42D0h`    | Input history buffer (SWITCH copy 1) |
| `10A42F0h`    | Input history buffer (SWITCH copy 2) |
| `10A4290h`    | Input history buffer (SWITCH copy 3) |
| `10A42B0h`    | Input history buffer (SWITCH copy 4, FFFFh cold) |

---

## Comparison to Total Carnage (Y-Unit Reference)

| Feature | Total Carnage | Saurian-front |
|---------|--------------|---------------|
| Input dispatch | SWSCAN + SWTAB + UNSTACK (process spawn per edge) | Direct BTST, no SWTAB |
| Process spawn | GETPC/CALLA patterns | GETPC B7 / JA pattern |
| Sound port | `1F00000h` | `1F00000h` (same) |
| INTCTL | `C0000110h` | `C0000110h` (same) |
| Object structure | DISP.EQU fields | Similar layout (to verify) |
| Field modes | SETF 10h,1,0 / 20h,1,1 | Identical |

---

## Files Referenced

- `ASM/game.asm` — raw 92,782-line TMS34010 disassembly (primary target)
- `ASM/MAIN.ASM` — reconstructed annotated source: boot, main loop, input system
- `Doc/notes.txt` — entry point note: POWERON at `FFFF4DE0`
- `carn-wolf/good/DISP.EQU` — object structure reference
- `carn-wolf/good/MPROC.EQU` — process structure and macro library
- `carn-wolf/good/SYS.INC` — Y-Unit hardware register map
- `carn-wolf/good/AUDIT.ASM` / `MAIN.ASM` — input system reference (SWSCAN, UNSTACK)
- `carn-wolf/good/GAME.EQU` — game constants and data structures
