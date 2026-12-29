; Saurian Front (Strike Force) on the Midway Wolf unit: hardware support code.
; The original program stays at FFE00000; tools/build.py patches its hardware
; accesses to call into this module (see CLAUDE.md).

	.title	"saurian wolf port"
	.mnolist

	.include "equ.inc"

	.def	wolf_boot,wdma_go,wpalreg,wctl_apply,wvbl,wmain
	.def	wcmos_rd,wcmos_wr,wprot_rd,wclrpal,wisr
	.def	boot_post
	.ref	bt_start
	.def	wl1,wl2,wl3,wl4,wl5,wl6,wflip,wsnd,wmenutab

	.text

;----------------------------------------------------------------------
; reset: bring the board up, then enter the game's own reset routine
wolf_boot:
	DINT
	SETF	16,1,0
	SETF	32,0,1
	MOVI	STACK,SP

	CLR	A0			; MK3's order: quiet what a reset may
	MOVE	A0,@INTENB,0		; have left running, system control,
	MOVE	A0,@DMACTRL,0		; then VMUX
	MOVE	A0,@DMACTRL,0
	MOVI	SYSCINIT,A0
	MOVE	A0,@SYSCTRL,0
	CLR	A0
	MOVE	A0,@VMUX,0
	MOVE	A0,@WDOG,0

	MOVI	30h,A0			; DCS sound board: reset ...
	MOVE	A0,@COINC,0
	MOVI	1000,A1
	DSJS	A1,$
	MOVI	20h,A0			; ... and release
	MOVE	A0,@COINC,0

	; DMA2: idle, full 512x512 clip window, 1:1 scale
	CLR	A0
	MOVE	A0,@DMALRSKIP,0
	MOVE	A0,@DMATEST,0
	MOVI	30h,A0			; config: top/bottom
	MOVE	A0,@DMACONF,0
	MOVI	01FF0000h,A0		; [511,0]
	MOVE	A0,@DMAWINDOW,1
	MOVI	10h,A0			; config: left/right
	MOVE	A0,@DMACONF,0
	MOVI	01FF0000h,A0
	MOVE	A0,@DMAWINDOW,1
	MOVI	30h,A0
	MOVE	A0,@DMACONF,0
	MOVI	01000100h,A0
	MOVE	A0,@DMASCALE,1

	JAUC	bt_start		; board test; clears all RAM

boot_post:
	MOVE	@CMOSVOL,A0,0		; stored volume: [~vv,vv], else default
	MOVE	A0,A1
	SRL	8,A1
	ANDI	0FFh,A1
	XORI	0FFh,A1
	ANDI	0FFh,A0
	CMP	A0,A1
	JREQ	boot_vol
	MOVI	VOLDEF,A0
boot_vol:
	MOVE	A0,@V_VOL,0

	MOVI	FASTROM,A0		; hot code -> RAM
	MOVI	FASTRAM,A1
	MOVI	FASTWORDS,A2
boot_f:
	MOVE	*A0+,*A1+,0
	DSJS	A2,boot_f
	MOVE	A0,@WDOG,0

	JA	G_RESET

	.sect	"fast"

;----------------------------------------------------------------------
; Run the blit described by the Y-unit register image at YD.
; All registers and ST preserved.
wdma_go:
	PUSHST
	DINT
	SETF	16,1,0
	SETF	32,0,1
	MMTM	SP,A0,A1,A2,A3,A4,A5,A6,A7
	MOVI	YD,A5
	CALLR	blit
	MMFM	SP,A0,A1,A2,A3,A4,A5,A6,A7
	POPST
	RETS

;----------------------------------------------------------------------
; Translate one Y-unit register block to DMA2 and start it.
; A5 = block (+00 cmd, +10 row skip, +20 source, +40 x/y, +60 w/h,
; +80 palette/colour).  Uses A0-A4,A6,A7; interrupts off; FS0=16, FS1=32.
; The queue interrupt runs this for every object, so it is written for size:
; one-word instructions, and DMA2 is loaded by longs (offset, x:y,
; width:height, palette:colour, then row skip:command).
blit:
	MOVE	*A5,A0,0		; command
	BTST	15,A0
	JRZ	bl_stop
	MOVE	*A5(60h),A3,1		; height : width
	MOVE	A3,A4
	SRL	16,A4			; height
	JRZ	bl_none
	SLL	22,A3
	SRL	22,A3			; width
	JRZ	bl_none
	MOVE	A0,A7
	SLL	28,A7
	SRL	30,A7			; op bits 2-3
	CMPI	3,A7
	JRZ	bl_fill
	MOVE	*A5(10h),A1,0		; row skip
	SEXT	A1,0
	MOVE	*A5(20h),A2,1		; source, 8 bits a pixel
	SLL	7,A2
	SRL	10,A2
	SLL	2,A2			; -> 4 bits a pixel
	BTST	4,A0			; X flip
	JRNZ	bl_flipx
	ADD	A3,A1
bl_s:
	ADDK	3,A1
	SRA	2,A1			; stride, pixels / 4
	JRN	bl_up
	SLL	2,A1
	ANDNI	20h,A0
bl_src:
	ADDI	GFX4,A2
	MOVI	DMAOFF,A6
	MOVE	A2,*A6+,1
	BTST	3,A0			; ops 0Ah/0Bh draw wrong on DMA2:
	JRZ	bl_xy
	ANDNI	02h,A0			; 08h/09h mean the same
bl_xy:
	MOVE	*A5(40h),A7,1		; y : x
	BTST	4,A0
	JRZ	bl_x
	ADD	A3,A7
	SUBK	1,A7			; destination = right edge
bl_x:
	BTST	5,A0
	JRZ	bl_y
	MOVE	A4,A2
	SUBK	1,A2
	SLL	16,A2
	ADD	A2,A7			; destination = bottom row
bl_y:
	MOVE	A7,*A6+,1
	SLL	16,A4
	OR	A1,A4
	MOVE	A4,*A6+,1		; height : width = stride
	MOVE	*A5(80h),A7,1		; colour : palette
	MOVE	A7,A2
	SLL	24,A2
	SRL	28,A2			; bank
	MOVE	A2,A4
	SLL	8,A4
	OR	A4,A2
	SRL	16,A7
	SLL	16,A7
	OR	A2,A7
	MOVE	A7,*A6+,1
	SUB	A3,A1			; end skip = stride - width
	SLL	26,A0
	SRL	26,A0
	ORI	DMAGO4,A0		; GO, 4 bits per pixel
	SLL	16,A0
	OR	A1,A0
	MOVE	A0,@DMALRSKIP,1		; row skip, then command
	RETS

bl_flipx:
	SUB	A3,A1			; stride = skip - w
	MOVE	A3,A7
	SUBK	1,A7
	SLL	2,A7
	SUB	A7,A2			; source = SAG - (w-1)
	JRUC	bl_s

bl_up:					; negative stride = vertical flip:
	SLL	2,A1
	NEG	A1			; start at the last row and let DMA2
	MOVE	A4,A7			; flip the destination
	SUBK	1,A7
	MPYS	A1,A7
	SLL	2,A7
	SUB	A7,A2
	ORI	20h,A0
	JRUC	bl_src

bl_fill:				; constant fill: no source, no skip
	ANDI	0Fh,A0
	MOVE	A3,A1
	MOVI	DMAX,A6
	JRUC	bl_xy

bl_none:
	RETS

bl_stop:				; a write without GO stops the blitter.
	CLR	A0			; DMA2 stays busy after one stop of a
	MOVE	A0,@DMACTRL,0		; running blit: write it twice
	MOVE	A0,@DMACTRL,0
	RETS

;----------------------------------------------------------------------
; The game wrote the DMA palette register (CPU pixel writes use it).
wpalreg:
	PUSHST
	SETF	16,0,0
	MMTM	SP,A0,A1
	MOVE	@YD+80h,A0,0
	ANDI	0F0h,A0
	SRL	4,A0
	MOVE	A0,A1
	SLL	8,A1
	OR	A1,A0
	MOVE	A0,@DMAPAL,0
	MMFM	SP,A0,A1
	POPST
	RETS

;----------------------------------------------------------------------
; The game wrote the Y-unit system control latch (V_YCTL).
wctl_apply:
	PUSHST
	SETF	16,0,0
	MMTM	SP,A0
	MOVE	@V_YCTL,A0,0
	ANDI	20h,A0			; video bank
	SLL	6,A0			; -> Wolf bit 11
	ORI	SYSCBASE,A0
	MOVE	A0,@SYSCTRL,0
	MOVE	A0,@WDOG,0		; the Y game feeds its dog here
	MMFM	SP,A0
	POPST
	RETS

	.text

;----------------------------------------------------------------------
; Copy changed pens of the 256-entry shadow palette to colour RAM.
; Y pen bbbbpppp -> Wolf entries bbbb kkkk pppp for every k.
wpal_flush:
	MMTM	SP,A0,A1,A2,A3,A4,A5,A6,A7
	MOVI	V_PAL,A0
	MOVI	V_PALC,A1
	MOVI	128,A2
pf_loop:
	MOVE	*A0+,A3,1		; two pens a compare
	MOVE	*A1+,A4,1
	CMP	A3,A4
	JRNE	pf_diff
pf_next:
	DSJS	A2,pf_loop
	MMFM	SP,A0,A1,A2,A3,A4,A5,A6,A7
	RETS
pf_diff:
	MOVE	A1,A5
	SUBI	20h,A5
	MOVE	A3,*A5,1
	MOVI	128,A7
	SUB	A2,A7			; pair number
	ADD	A7,A7			; first pen
	CALLR	pf_pen
	SRL	16,A3
	ADDK	1,A7
	CALLR	pf_pen
	JRUC	pf_next
pf_pen:					; A3 = colour, A7 = pen
	MOVE	A7,A5
	ANDI	0F0h,A5
	SLL	4,A5
	MOVE	A7,A6
	ANDI	0Fh,A6
	OR	A6,A5
	SLL	4,A5			; entry -> bit address
	ADDI	COLRAM,A5
	MOVK	16,A6
pf_bank:
	MOVE	A3,*A5,0
	ADDI	100h,A5
	DSJS	A6,pf_bank
	RETS

;----------------------------------------------------------------------
; replaces "MOVE @INTPEND,B1" at the top of the display interrupt
wvbl:
	PUSHST
	SETF	16,0,0
	CALLR	wpal_flush
	CALLR	svbl
	CALLR	stest
	POPST
	MOVE	@INTPEND,B1,0
	RETS

;----------------------------------------------------------------------
; The Y unit's test switch is a toggle, the Wolf's (IN2 bit 4, low) a push
; button: each press flips V_TEST, which the switch read stubs show the game
; as the switch.  A press is down two vblanks after having been up.
stest:
	MMTM	SP,A0,A1
	MOVE	@INPUTS2,A0,0
	NOT	A0
	SRL	4,A0
	ANDI	1,A0
	MOVE	@V_TBTN,A1,0
	SLL	1,A1
	OR	A0,A1
	ANDI	7,A1
	MOVE	A1,@V_TBTN,0
	CMPI	3,A1			; up, down, down
	JRNE	st_x
	MOVE	@V_TEST,A0,0
	XORI	1,A0
	MOVE	A0,@V_TEST,0
st_x:
	MMFM	SP,A0,A1
	RETS

;----------------------------------------------------------------------
; main loop head (replaces "MOVI 1000000h,A13")
wmain:
	MOVE	A0,@WDOG,0
	MOVI	1000000h,A13
	RETS

;----------------------------------------------------------------------
; replaces the game's palette-RAM clear (which also swept the DMA registers)
wclrpal:
	PUSHST
	SETF	16,0,0
	MMTM	SP,A0,A1,A2
	CLR	A0
	MOVI	V_PAL,A1
	MOVI	2*256/2,A2		; shadow and copy, as longs
cp_1:
	MOVE	A0,*A1+,1
	DSJS	A2,cp_1
	MOVI	COLRAM,A1
	MOVI	4096,A2
cp_2:
	MOVE	A0,*A1+,1
	DSJS	A2,cp_2
	MOVE	A0,@WDOG,0
	MMFM	SP,A0,A1,A2
	POPST
	RETS

;----------------------------------------------------------------------
; CMOS.  The Y-unit pages 4 x 1000h words with control bits 6-7; the Wolf
; CMOS is linear.  A7 = Y address, A0 = byte.
wcmos_rd:
	MMTM	SP,A1
	PUSHST
	SETF	16,0,0
	MOVE	@V_YCTL,A1,0
	ANDI	0C0h,A1
	SLL	10,A1			; page * 10000h
	ADD	A7,A1
	MOVE	*A1,A0,0
	POPST
	MMFM	SP,A1
	ANDI	0FFh,A0
	RETS

wcmos_wr:
	MMTM	SP,A1,A2,A14
	PUSHST
	DINT
	SETF	16,0,0
	MOVE	@V_YCTL,A14,0
	ANDI	0C0h,A14
	SLL	10,A14
	ADD	A7,A14
	ANDNI	0Fh,A14
	MOVE	*A14,A1,0
	ANDI	0FF00h,A1
	MOVE	A0,A2
	ANDI	0FFh,A2
	OR	A2,A1
	MOVE	A1,@CMOSWE,0		; write enable, then the write
	MOVE	A1,*A14,0
	POPST
	MMFM	SP,A1,A2,A14
	RETS

;----------------------------------------------------------------------
; Strike Force "protection" read: echoes [10A4390h] << 4
wprot_rd:
	PUSHST
	SETF	16,0,0
	MOVE	@R_PROT,A0,0
	SLL	4,A0
	MOVE	A0,@V_PROT,0
	POPST
	MOVE	@V_PROT,A0,0
	RETS

;----------------------------------------------------------------------
; Sound.  The game talks to the Y-unit's CVSD board through one latch: a call
; is "FDxxh" (code xx, strobe low) followed by "FFxxh", and bit 8 low resets
; the board.  On DCS the playlist number is the game's code (tools/sound/).
; A DCS call is two bytes, each sent once the board has taken the one before.
; wsnd replaces "MOVE reg,@01E00000h" (value already in V_SND).
wsnd:
	PUSHST
	DINT
	SETF	16,0,0
	MMTM	SP,A0,A1
	MOVE	@V_SND,A0,0
	BTST	8,A0
	JRZ	ws_stop			; board reset: silence
	BTST	9,A0
	JRNZ	ws_done			; strobe release
	SLL	24,A0
	SRL	24,A0
	JRZ	ws_stop
	MOVE	A0,A1			; the Y unit's music fades: 20h-2Fh
	SUBI	20h,A1			; (dropped) with 60h-6Fh, sent as
	CMPI	10h,A1			; track 0's volume instead
	JRLO	ws_done
	MOVE	A0,A1
	SUBI	60h,A1
	CMPI	10h,A1
	JRHS	ws_put
	SLL	4,A1
	ADDI	musvol,A1
	MMTM	SP,A2
	MOVE	*A1,A2,0
	MOVI	055ABh,A0		; track 0 volume: 55ABh, [vv,~vv]
	CALLR	sput
	MOVE	A2,A0
	MMFM	SP,A2
ws_put:
	CALLR	sput
	JRUC	ws_go
ws_stop:
	CLR	A0			; stop all, music volume back to full
	CALLR	sput
	MOVI	055ABh,A0
	CALLR	sput
	MOVI	0FF00h,A0
	CALLR	sput
ws_go:
	CALLR	spump
ws_done:
	MMFM	SP,A0,A1
	POPST
	RETS

; the original board's music level at the 16 fade steps (rip.lua)
musvol:
	.word	0FF00h,0DE21h,0BE41h,09B64h,07B84h,06798h,052ADh,048B7h
	.word	043BCh,03CC3h,037C8h,02FD0h,025DAh,017E8h,00DF2h,005FAh

; queue call A0 (a full ring drops the call).  Interrupts off; trashes A1.
sput:
	MOVE	@V_SHEAD,A1,0
	ADDK	16,A1
	ANDI	3FFh,A1
	MMTM	SP,A2
	MOVE	@V_STAIL,A2,0
	CMP	A2,A1
	JREQ	sput_x
	MOVE	@V_SHEAD,A2,0
	ADDI	V_SQ,A2
	MOVE	A0,*A2,0
	MOVE	A1,@V_SHEAD,0
sput_x:
	MMFM	SP,A2
	RETS

; send what the board will take now.  Interrupts off; trashes A0,A1.
spump:
	MOVE	@V_SSTATE,A0,0
	CMPI	3,A0
	JRNE	sp_x
sp_next:
	CALLR	sready
	JRZ	sp_x
	MOVE	@V_SLOW,A0,0
	JRZ	sp_high
	SLL	24,A0			; second byte of the call in flight
	SRL	24,A0
	CALLR	sbyte
	CLR	A0
	MOVE	A0,@V_SLOW,0
	MOVE	@V_SHOLD,A0,0		; that was a stop: the queue waits
	JRNZ	sp_x
	JRUC	sp_next
sp_high:
	MOVE	@V_SHOLD,A0,0
	JRNZ	sp_x
	MOVE	@V_VOLPEND,A0,0
	JRZ	sp_q
	DEC	A0
	MOVE	A0,@V_VOLPEND,0
	JRZ	sp_vol
	MOVI	055AAh,A0		; master volume: 55AAh, [vv,~vv]
	JRUC	sp_call
sp_vol:
	MOVE	@V_VOL,A0,0
	MOVE	A0,A1
	NOT	A1
	ANDI	0FFh,A1
	SLL	8,A0
	OR	A1,A0
	JRUC	sp_call
sp_q:
	MOVE	@V_STAIL,A1,0
	MOVE	@V_SHEAD,A0,0
	CMP	A0,A1
	JREQ	sp_x
	MOVE	A1,A0
	ADDI	V_SQ,A0
	MOVE	*A0,A0,0
	ADDK	16,A1
	ANDI	3FFh,A1
	MOVE	A1,@V_STAIL,0
	CMPI	0,A0			; stop codes 00h, 7Dh, 7Fh: the board
	JREQ	sp_stop			; drops a call that follows within 8 ms,
	CMPI	07Dh,A0			; so hold the queue until the second
	JREQ	sp_stop			; vblank from now
	CMPI	07Fh,A0
	JRNE	sp_call
sp_stop:
	MOVK	2,A1
	MOVE	A1,@V_SHOLD,0
sp_call:
	MOVE	A0,A1
	ANDI	0FFh,A1
	ORI	100h,A1
	MOVE	A1,@V_SLOW,0
	SRL	8,A0
	CALLR	sbyte
	JRUC	sp_next
sp_x:
	RETS

; NZ = the board took the last byte; polls for some tens of microseconds
sready:
	MOVI	200,A1
sr_1:
	MOVE	@SOUNDIRQ,A0,0
	ANDI	800h,A0
	JRNZ	sr_x
	DSJS	A1,sr_1
	CLR	A0
sr_x:
	RETS

sbyte:
	MOVE	A0,@DCSDATA,0
	MOVK	5,A1
	DSJS	A1,$			; let the ready bit drop
	RETS

;----------------------------------------------------------------------
; once a vblank: the board's boot report, the volume buttons, the queue
svbl:
	PUSHST
	DINT
	SETF	16,0,0
	MMTM	SP,A0,A1,A2
	MOVE	@V_SHOLD,A0,0
	JRZ	sv_nohold
	DEC	A0
	MOVE	A0,@V_SHOLD,0
sv_nohold:
	MOVE	@SOUNDIRQ,A0,0
	ANDI	400h,A0
	JRNZ	sv_state		; nothing to read
	MOVE	@DCSDATA,A0,0
	ANDI	0FFh,A0
	CMPI	079h,A0
	JRNE	sv_st
	MOVK	1,A0			; booted; a status byte follows
	JRUC	sv_set
sv_st:
	MOVE	@V_SSTATE,A0,0
	CMPI	1,A0
	JRNE	sv_state
	MOVI	90,A0			; it ignores a volume for about a second
	MOVE	A0,@V_STIME,0
	MOVK	2,A0
sv_set:
	MOVE	A0,@V_SSTATE,0
sv_state:
	MOVE	@V_SSTATE,A0,0
	CMPI	3,A0
	JREQ	sv_up
	CMPI	2,A0
	JREQ	sv_settle
	MOVE	@V_STIME,A0,0		; no report after 6 s: carry on anyway
	INC	A0
	MOVE	A0,@V_STIME,0
	CMPI	360,A0
	JRLT	sv_x
	MOVK	1,A0
	MOVE	A0,@V_STIME,0
	MOVK	2,A0
	MOVE	A0,@V_SSTATE,0
	JRUC	sv_x
sv_settle:
	MOVE	@V_STIME,A0,0
	DEC	A0
	MOVE	A0,@V_STIME,0
	JRGT	sv_x
	MOVK	3,A0
	MOVE	A0,@V_SSTATE,0
	MOVK	2,A0
	MOVE	A0,@V_VOLPEND,0
	JRUC	sv_up1
sv_up:
	MOVE	@INPUTS2,A0,0		; coin door: bit 11 down, bit 12 up (low)
	NOT	A0
	ANDI	1800h,A0
	JRNZ	sv_held
	MOVE	A0,@V_VOLBTN,0
	JRUC	sv_up1
sv_held:
	MOVE	@V_VOLBTN,A1,0
	JRZ	sv_step
	DEC	A1
	MOVE	A1,@V_VOLBTN,0
	JRUC	sv_up1
sv_step:
	MOVK	12,A1
	MOVE	A1,@V_VOLBTN,0
	BTST	12,A0
	CALLR	svstep			; NZ = up
sv_up1:
	CALLR	spump
sv_x:
	MMFM	SP,A0,A1,A2
	POPST
	RETS

; one step of 8: NZ up, Z down.  Takes effect and is kept in CMOS.
; Trashes A0,A1; interrupts off.
svstep:
	JRZ	svs_dn			; before anything that sets Z
	MOVE	@V_VOL,A1,0
	ADDK	8,A1
	CMPI	0FFh,A1
	JRLE	svs_new
	MOVI	0FFh,A1
	JRUC	svs_new
svs_dn:
	MOVE	@V_VOL,A1,0
	SUBK	8,A1
	JRNN	svs_new
	CLR	A1
svs_new:
	MOVE	A1,@V_VOL,0
	MOVK	2,A0
	MOVE	A0,@V_VOLPEND,0
	MOVE	A1,A0
	NOT	A0
	ANDI	0FFh,A0
	SLL	8,A0
	OR	A1,A0
	MOVE	A0,@CMOSWE,0		; write enable, then the write
	MOVE	A0,@CMOSVOL,0
	RETS

; Operator menu: the game's screens and a volume screen before the switch
; test (the table, "wmenutab", is written by build.py into game.inc's
; companion menu.inc).  The game's dispatcher moves on with P1 start.
	.include "menu.inc"

; a game process, like its music test
wvolscr:
	CLR	A14
	MOVE	A14,@R_PROC1,0
	MOVE	A14,@R_PROC2,1
	CALLA	G_CLRSCR
	CLR	A3
	CLR	A5
	CALLA	G_SNDSEND		; silence, then a tune to judge by
	MOVI	G_TUNE,A0
	CALLA	G_SNDPLAY
vs_draw:
	CALLA	G_CLRSCR
	MOVI	vs_title,A8
	MOVI	vs_r1,A7
	MOVE	A7,-*A12,1
	.include "title.inc"
vs_r1:
	MOVE	@V_VOL,A0,0		; level 0-31, two digits
	ANDI	0FFh,A0
	MOVE	A0,@V_VSHOWN,0
	SRL	3,A0
	MOVI	30h,A1
vs_tens:
	CMPI	10,A0
	JRLT	vs_ones
	SUBI	10,A0
	INC	A1
	JRUC	vs_tens
vs_ones:
	ADDI	30h,A0
	SLL	8,A0
	OR	A1,A0
	MOVE	A0,@V_VOLSTR,0
	CLR	A0
	MOVE	A0,@V_VOLSTR+16,0
	MOVI	V_VOLSTR,A8
	MOVI	0101h,A6
	MOVK	1,A10
	MOVI	G_FONT,A11
	MOVI	008000C8h,A9
	MOVI	vs_loop,A7
	MOVE	A7,-*A12,1
	JA	G_PRINT
vs_loop:
	MOVK	1,A0
	CALLA	G_SLEEP
	MOVE	@SWITCH,A0,0		; up/down, either player
	NOT	A0
	MOVE	A0,A1
	SRL	8,A1
	OR	A1,A0
	ANDI	3,A0
	JRNZ	vs_held
	MOVE	A0,@V_VSHELD,0
	JRUC	vs_same
vs_held:
	MOVE	@V_VSHELD,A1,0
	JRZ	vs_step
	DEC	A1
	MOVE	A1,@V_VSHELD,0
	JRUC	vs_same
vs_step:
	MOVK	12,A1
	MOVE	A1,@V_VSHELD,0
	PUSHST
	DINT
	BTST	0,A0			; bit 0 = up
	CALLR	svstep
	POPST
vs_same:
	MOVE	@V_VOL,A0,0		; the coin door buttons count too
	ANDI	0FFh,A0
	MOVE	@V_VSHOWN,A1,0
	CMP	A1,A0
	JRNE	vs_draw
	JRUC	vs_loop

; the prototype has no heading routine: print ours, then continue as
; G_TITLE does (A8 = two strings, return address on *A12)
wtitle:
	MOVI	0101h,A6
	MOVK	2,A10
	CLR	A0
	MOVI	G_FONT,A11
	MOVI	001E00C8h,A9
	MOVI	wt_1,A7
	MOVE	A7,-*A12,1
	JA	G_PRINT
wt_1:
	CLR	A0
	MOVK	1,A10
	MOVI	005000C8h,A9
	MOVI	G_FONT,A11
	MOVI	wt_2,A7
	MOVE	A7,-*A12,1
	JA	G_PRINT
wt_2:
	MMFM	A12,A7
	JUMP	A7

vs_title:
	.string	"SOUND VOLUME"
	.byte	0
	.string	"JOYSTICK UP AND DOWN CHANGES IT"
	.byte	0
	.even

	.sect	"fast"

;----------------------------------------------------------------------
; DMA-done interrupt (was FFE00000): pop the next queued blit.  A queue
; record is a register block, so it is translated where it lies.
wisr:
	MOVE	B14,-*SP,1
	CMP	B12,B13			; an interrupt with nothing queued must
	JRLE	isr_empty		; not pop: the next record queued would
	MMTM	SP,A0,A1,A2,A3,A4,A5,A6,A7	; count as done and never be drawn
	SUBI	0A0h,B13
	MOVE	B13,A5
	CALLR	blit
	CMP	B12,B13
	JRGT	isr_done
	SETF	1,0,0
	CLR	B14
	MOVE	B14,@0C0000111h,0	; queue empty: DMA interrupt off
isr_done:
	MMFM	SP,A0,A1,A2,A3,A4,A5,A6,A7
	MOVE	*SP+,B14,1
	RETI
isr_empty:
	SETF	1,0,0
	CLR	B14
	MOVE	B14,@0C0000111h,0
	MOVE	*SP+,B14,1
	RETI

;----------------------------------------------------------------------
; The six places that start a blit by writing the whole register block.
; Each replays the instructions it replaced, then translates.
; FFE00740: the object loop's direct launch.  The block to write is in
; A7 (palette:colour), A9 (height:width), A10 (y:x), A11 (source) and A12
; (row skip:command); A1-A3, A6, A7, A9-A12 are all reloaded for the next
; object, so it goes straight to DMA2.  Anything unusual takes the general path.
wl1:
	MOVE	A9,B11			; the game's busy estimate uses this
	MOVE	A12,A1
	BTST	15,A1
	JRZ	wl1_gen
	MOVE	A1,A2
	SLL	28,A2
	SRL	30,A2
	CMPI	3,A2			; constant fill
	JRZ	wl1_gen
	MOVE	A9,A2
	SRL	16,A2			; height
	JRZ	wl1_gen
	SLL	22,A9
	SRL	22,A9			; width
	JRZ	wl1_gen
	MOVE	A12,A6
	SRA	16,A6			; row skip
	BTST	4,A1
	JRNZ	wl1_fx
	ADD	A9,A6
	JRUC	wl1_s
wl1_fx:
	SUB	A9,A6
wl1_s:
	ADDK	3,A6
	SRA	2,A6			; stride / 4
	JRN	wl1_gen			; vertical flip
	SLL	2,A6
	SLL	7,A11
	SRL	10,A11
	SLL	2,A11			; source, 4 bits a pixel
	BTST	4,A1
	JRZ	wl1_nx
	MOVE	A9,A12
	SUBK	1,A12
	ADD	A12,A10			; destination = right edge
	SLL	2,A12
	SUB	A12,A11			; source = SAG - (w-1)
wl1_nx:
	ADDI	GFX4,A11
	MOVI	DMAOFF,A12
	MOVE	A11,*A12+,1
	MOVE	A10,*A12+,1
	SLL	16,A2
	OR	A6,A2
	MOVE	A2,*A12+,1		; height : stride
	MOVE	A7,A2
	SLL	24,A2
	SRL	28,A2
	MOVE	A2,A11
	SLL	8,A11
	OR	A11,A2
	SRL	16,A7
	SLL	16,A7
	OR	A2,A7
	MOVE	A7,*A12+,1		; colour : palette
	SUB	A9,A6			; end skip
	BTST	3,A1
	JRZ	wl1_op
	ANDNI	02h,A1
wl1_op:
	SLL	27,A1
	SRL	27,A1			; bits 0-4
	ORI	DMAGO4,A1
	SLL	16,A1
	OR	A6,A1
	MOVE	A1,@DMALRSKIP,1		; row skip, then command
	JA	G_NEXTOBJ

wl1_gen:
	MOVE	B11,A9
	MMTM	A3,A7,A9,A10,A11
	RL	16,A12
	MOVE	A12,-*A3,0
	RL	16,A12
	MOVE	A12,-*A3,0
	CALLA	wdma_go
	JA	G_NEXTOBJ

wl2:					; FFE02C50: background blocks
	RL	16,A6
	MOVE	A6,-*A7,0
	RL	16,A6
	MOVE	A6,-*A7,0
	CALLA	wdma_go
	JA	G_WL2

wl3:					; FFE148B0: screen clear
	MOVI	800Ch,A0
	MOVE	A0,-*A7,0
	CALLA	wdma_go
	JA	G_WL3

wl4:					; FFE28400: single cell
	RL	16,A5
	MOVE	A5,-*A7,0
	RL	16,A5
	MOVE	A5,-*A7,0
	CALLA	wdma_go
	JA	G_WL4

wl5:					; FFE30FC0: erase fill in the DIRQ
	MOVI	800Ch,B0
	MOVE	B0,-*B1,0
	CALLA	wdma_go
	JA	G_WL5

; FFE30240: a page flip is due (display interrupt).  The game then stops the
; blitter and clears the next page; DMA2 draws more slowly than it expects, so
; hold the flip for a vblank while blits are queued or running (two at most).
wflip:
	CMP	B12,B13
	JRGT	wf_busy
	MOVE	@DMACTRL,B0,0
	BTST	15,B0
	JRZ	wf_go
wf_busy:
	MOVE	@V_DEFER,B0,0
	CMPI	2,B0
	JRGE	wf_go
	ADDK	1,B0
	MOVE	B0,@V_DEFER,0
	MMFM	SP,B0,B1
	RETI
wf_go:
	CLR	B0
	MOVE	B0,@V_DEFER,0
	MOVE	B0,@R_FLIP,0		; the replaced instructions
	JA	G_WFLIP

wl6:					; FFE6F0E0: star loop.  Its register pointers
	MOVE	*A2,A0,0		; are patched to DMA2's own; only wait
	JRN	wl6			; (the blitter is held in vertical blank)
	MOVE	A10,*A9,0
	MOVE	A11,*A8,0
	MOVE	A12,*A7,0
	MOVE	A13,*A6,0
	MOVE	A3,*A2,0
	JA	G_WL6

	.end
