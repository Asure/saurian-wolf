; Power-on board test for the Wolf unit: RAM (then cleared), colour RAM, video
; RAM, program and graphics ROM checksums, CMOS, DCS.  Entered from wolf_boot
; with the board initialised, interrupts off and nothing else assumed; leaves
; through boot_post.  FS0 = 16, FS1 = 32.

	.title	"saurian wolf board test"
	.mnolist

	.include "equ.inc"

	.def	bt_start
	.ref	boot_post

RAMLONGS	.equ	20000h		; 01000000h-013FFFFFh
VRLONGS		.equ	20000h		; 00000000h-003FFFFFh, per bank
CRWORDS		.equ	8000h
PATTERN		.equ	05A5A5A5Ah
CMOSTST		.equ	01450010h
VCOUNT		.equ	0C00001D0h
ROMSUMS		.equ	0FFDFFF00h	; expected sums, written by tools/build.py
TXTX		.equ	12
WHITE		.equ	1
GREEN		.equ	2
RED		.equ	3
YELLOW		.equ	4

	.text

;----------------------------------------------------------------------
; DRAM.  No stack yet.  A6 collects wrong bits.
bt_start:
	CLR	A6
	MOVI	PATTERN,A7
br_pass:
	MOVI	01000000h,A0		; write address ^ pattern
	MOVI	RAMLONGS,A2
br_w:
	MOVE	A0,A1
	XOR	A7,A1
	MOVE	A1,*A0+,1
	MOVE	A2,A5
	SLL	20,A5
	JRNZ	br_w1
	MOVE	A5,@WDOG,0
br_w1:
	DSJ	A2,br_w
	MOVI	01000000h,A0		; read it back
	MOVI	RAMLONGS,A2
br_r:
	MOVE	A0,A1
	XOR	A7,A1
	MOVE	*A0+,A3,1
	XOR	A3,A1
	OR	A1,A6
	MOVE	A2,A5
	SLL	20,A5
	JRNZ	br_r1
	MOVE	A5,@WDOG,0
br_r1:
	DSJ	A2,br_r
	NOT	A7			; second pass with the inverse
	CMPI	PATTERN,A7
	JRNE	br_pass

	CLR	A1			; clear all of it, whatever the result
	MOVI	01000000h,A0
	MOVI	RAMLONGS,A2
br_c:
	MOVE	A1,*A0+,1
	MOVE	A2,A5
	SLL	20,A5
	JRNZ	br_c1
	MOVE	A5,@WDOG,0
br_c1:
	DSJ	A2,br_c

	MOVE	A6,A6
	JRZ	br_ok
	MOVI	7C00h,A0		; bad RAM: red screen, stop here
	MOVE	A0,@COLRAM,0
	CLR	A0
	MOVE	A0,@DMAPAL,0
	CLR	A0
	CLR	A1
	MOVI	VRLONGS,A2
br_red:
	MOVE	A1,*A0+,1
	MOVE	A2,A5
	SLL	20,A5
	JRNZ	br_red1
	MOVE	A5,@WDOG,0
br_red1:
	DSJ	A2,br_red
	MOVI	VIDTAB,A0
	MOVI	0C0000000h,A1
	MOVI	1Ch,A2
br_vid:
	MOVE	*A0+,*A1+,0
	DSJS	A2,br_vid
br_halt:
	CLR	A0
	MOVE	A0,@WDOG,0
	JRUC	br_halt

br_ok:
	MOVI	STACK,SP

;----------------------------------------------------------------------
; colour RAM, 15 bits a word
	CLR	A6
	MOVI	5A5Ah,A7
bc_pass:
	MOVI	COLRAM,A0
	CLR	A1
	MOVI	CRWORDS,A2
bc_w:
	MOVE	A1,A3
	XOR	A7,A3
	MOVE	A3,*A0+,0
	INC	A1
	DSJ	A2,bc_w
	CLR	A0
	MOVE	A0,@WDOG,0
	MOVI	COLRAM,A0
	CLR	A1
	MOVI	CRWORDS,A2
bc_r:
	MOVE	A1,A3
	XOR	A7,A3
	MOVE	*A0+,A4,0
	XOR	A4,A3
	ANDI	7FFFh,A3
	OR	A3,A6
	INC	A1
	DSJ	A2,bc_r
	CLR	A0
	MOVE	A0,@WDOG,0
	XORI	0FFFFh,A7
	CMPI	5A5Ah,A7
	JRNE	bc_pass
	MOVE	A6,@BT_CRAM,1

	CLR	A1
	MOVI	COLRAM,A0
	MOVI	CRWORDS,A2
bc_c:
	MOVE	A1,*A0+,0
	DSJS	A2,bc_c
	MOVI	7FFFh,A0
	MOVE	A0,@COLRAM+10h,0	; pen 1 white
	MOVI	03E0h,A0
	MOVE	A0,@COLRAM+20h,0	; 2 green
	MOVI	7C00h,A0
	MOVE	A0,@COLRAM+30h,0	; 3 red
	MOVI	7FE0h,A0
	MOVE	A0,@COLRAM+40h,0	; 4 yellow

;----------------------------------------------------------------------
; video RAM: bank 1 holds the pixels, bank 0 their palette bytes
	CLR	A0
	MOVE	A0,@DMAPAL,0
	CLR	A6
	CALLR	bv_bank			; bank 1 (SYSCINIT)
	MOVI	SYSCBASE,A0
	MOVE	A0,@SYSCTRL,0
	CALLR	bv_bank
	MOVI	SYSCINIT,A0		; leaves bank 1 selected for drawing
	MOVE	A0,@SYSCTRL,0
	MOVE	A6,@BT_VRAM,1
	CLR	A1
	CALLR	bv_fill0

	MOVI	VIDTAB,A0		; screen on
	MOVI	0C0000000h,A1
	MOVI	1Ch,A2
bt_vid:
	MOVE	*A0+,*A1+,0
	DSJS	A2,bt_vid

	MOVI	s_title,A0
	MOVI	80,A1
	MOVI	20,A2
	MOVK	YELLOW,A3
	CALLR	text
	MOVI	s_ram,A0
	MOVI	44,A2
	CALLR	label
	CLR	A4
	CALLR	verdict			; a bad RAM never gets here
	MOVI	s_cram,A0
	MOVI	58,A2
	CALLR	label
	MOVE	@BT_CRAM,A4,1
	CALLR	verdict
	MOVI	s_vram,A0
	MOVI	72,A2
	CALLR	label
	MOVE	@BT_VRAM,A4,1
	CALLR	verdict

;----------------------------------------------------------------------
; program ROMs: U54 even bytes, U63 odd bytes, all of FF800000h up but the
; table of sums.  A8 = U54 (two halves added at the end), A9 = U63.
	MOVI	s_prg,A0
	MOVI	86,A2
	CALLR	label
	CLR	A8
	CLR	A9
	MOVI	0FF800000h,A0
	MOVI	(ROMSUMS-0FF800000h)/32,A2
	CALLR	sum2
	MOVI	0FFE00000h,A0
	MOVI	10000h,A2
	CALLR	sum2
	MOVI	ROMSUMS,A11
	MOVI	112,A1
	MOVI	86,A2
	MOVI	s_u54,A0
	MOVE	A8,A4
	CALLR	fold
	CALLR	chip
	MOVI	s_u63,A0
	MOVE	A9,A4
	CALLR	fold
	CALLR	chip

; graphics ROMs: four a bank, one byte lane each
	MOVI	s_gfx,A0
	MOVI	100,A2
	CALLR	label
	MOVI	02000000h,A0
	CALLR	sum4
	MOVI	112,A1
	MOVI	100,A2
	MOVI	s_u133,A0
	MOVE	A8,A4
	CALLR	chip
	MOVI	s_u132,A0
	MOVE	A9,A4
	CALLR	chip
	MOVI	s_u131,A0
	MOVE	A8,A4
	SRL	16,A4
	CALLR	chip
	MOVI	s_u130,A0
	MOVE	A9,A4
	SRL	16,A4
	CALLR	chip
	MOVI	04000000h,A0
	CALLR	sum4
	MOVI	112,A1
	MOVI	114,A2
	MOVI	s_u129,A0
	MOVE	A8,A4
	CALLR	chip
	MOVI	s_u128,A0
	MOVE	A9,A4
	CALLR	chip
	MOVI	s_u127,A0
	MOVE	A8,A4
	SRL	16,A4
	CALLR	chip
	MOVI	s_u126,A0
	MOVE	A9,A4
	SRL	16,A4
	CALLR	chip

;----------------------------------------------------------------------
; CMOS: one spare word, put back afterwards
	MOVI	s_cmos,A0
	MOVI	128,A2
	CALLR	label
	CLR	A4
	MOVE	@CMOSTST,A7,0
	MOVI	5A5Ah,A8
	CALLR	cmos1
	MOVI	0A5A5h,A8
	CALLR	cmos1
	MOVE	A7,@CMOSWE,0
	MOVE	A7,@CMOSTST,0
	CALLR	verdict

;----------------------------------------------------------------------
; DCS: its own test ends in the report 79h, status (1 = good).  It does not
; wait for the 79h to be read, so by now only the status may be left.  The
; sound driver is told where the board is, as it would have found out itself.
	MOVI	s_snd,A0
	MOVI	142,A2
	CALLR	label
	MOVI	360,A8			; frames to wait
	CALLR	dcsbyte
	JRN	bt_nosnd
	CMPI	079h,A0
	JRNE	bt_status
	CALLR	dcsbyte
	JRN	bt_nosnd
bt_status:
	MOVE	A0,A4
	DEC	A4			; 0 = passed
	MOVI	90,A0			; it ignores a volume for about a second
	MOVE	A0,@V_STIME,0
	MOVK	2,A0
	MOVE	A0,@V_SSTATE,0
	JRUC	bt_snd
bt_nosnd:
	MOVK	1,A4
bt_snd:
	CALLR	verdict

;----------------------------------------------------------------------
	MOVE	@BT_FAIL,A0,0
	JRNZ	bt_failed
	MOVI	s_pass,A0
	MOVI	80,A1
	MOVI	170,A2
	MOVK	GREEN,A3
	CALLR	text
	MOVI	90,A8
bt_hold:
	CALLR	frame
	DSJ	A8,bt_hold
	JRUC	bt_done
bt_failed:
	MOVI	s_fail,A0
	MOVI	64,A1
	MOVI	170,A2
	MOVK	RED,A3
	CALLR	text
bt_wait:
	CALLR	frame
	MOVE	@INPUTS2,A0,0		; 1 player start (low)
	BTST	2,A0
	JRNZ	bt_wait
bt_done:
	CLR	A1			; blank the screen again
	CALLR	bv_fill0
	CLR	A0
	MOVE	A0,@COLRAM+10h,0
	MOVE	A0,@COLRAM+20h,0
	MOVE	A0,@COLRAM+30h,0
	MOVE	A0,@COLRAM+40h,0
	JAUC	boot_post

;----------------------------------------------------------------------
; test the selected video bank; wrong bits -> A6.  Trashes A0-A3,A5,A7.
bv_bank:
	MOVI	PATTERN,A7
bv_pass:
	CLR	A0
	MOVI	VRLONGS,A2
bv_w:
	MOVE	A0,A1
	XOR	A7,A1
	MOVE	A1,*A0+,1
	MOVE	A2,A5
	SLL	20,A5
	JRNZ	bv_w1
	MOVE	A5,@WDOG,0
bv_w1:
	DSJ	A2,bv_w
	CLR	A0
	MOVI	VRLONGS,A2
bv_r:
	MOVE	A0,A1
	XOR	A7,A1
	MOVE	*A0+,A3,1
	XOR	A3,A1
	OR	A1,A6
	MOVE	A2,A5
	SLL	20,A5
	JRNZ	bv_r1
	MOVE	A5,@WDOG,0
bv_r1:
	DSJ	A2,bv_r
	NOT	A7
	CMPI	PATTERN,A7
	JRNE	bv_pass
	CLR	A1
; fill the selected bank with A1.  Trashes A0,A2,A5.
bv_fill0:
	CLR	A0
	MOVI	VRLONGS,A2
bv_c:
	MOVE	A1,*A0+,1
	MOVE	A2,A5
	SLL	20,A5
	JRNZ	bv_c1
	MOVE	A5,@WDOG,0
bv_c1:
	DSJ	A2,bv_c
	RETS

; A2 longs from A0: even bytes summed into A8, odd into A9 (both halves
; count).  Trashes A0-A3,A5,A7.
sum2:
	MOVI	0FF00FF00h,A7
s2_1:
	MOVE	*A0+,A1,1
	MOVE	A1,A3
	ANDN	A7,A1
	SRL	8,A3
	ANDN	A7,A3
	ADDXY	A1,A8
	ADDXY	A3,A9
	MOVE	A2,A5
	SLL	20,A5
	JRNZ	s2_2
	MOVE	A5,@WDOG,0
s2_2:
	DSJ	A2,s2_1
	RETS

; one 4 MB graphics bank at A0: lanes 0,2 -> A8 halves, lanes 1,3 -> A9
sum4:
	CLR	A8
	CLR	A9
	MOVI	100000h,A2
	JRUC	sum2

; draw the chip name A0 and whether sum A4 (16 bits) is the expected *A11+,
; at x A1, y A2; moves A1 on.
chip:
	MMTM	SP,A3,A4,A5
	ZEXT	A4,0
	MOVE	*A11+,A5,0
	ZEXT	A5,0
	MOVK	WHITE,A3
	CALLR	text
	ADDK	8,A1
	MOVI	s_ok,A0
	MOVK	GREEN,A3
	CMP	A5,A4
	JREQ	ch_2
	MOVI	s_bad,A0
	MOVK	RED,A3
	MOVK	1,A5
	MOVE	A5,@BT_FAIL,0
ch_2:
	CALLR	text
	ADDK	8,A1
	MMFM	SP,A3,A4,A5
	RETS

; add the two halves of a program ROM sum in A4.  Trashes A5.
fold:
	MOVE	A4,A5
	SRL	16,A5
	ADD	A5,A4
	RETS

; write CMOS test word A8 and read it back; a difference sets A4
cmos1:
	MOVE	A8,@CMOSWE,0
	MOVE	A8,@CMOSTST,0
	MOVE	@CMOSTST,A0,0
	MOVE	A8,A1
	ZEXT	A0,0
	ZEXT	A1,0
	CMP	A0,A1
	JREQ	cm_x
	MOVK	1,A4
cm_x:
	RETS

; wait for one frame.  Trashes A0,A1.
frame:
	CLR	A0
	MOVE	A0,@WDOG,0
fr_1:
	MOVE	@VCOUNT,A0,0
	CMPI	100,A0
	JRLT	fr_1
fr_2:
	MOVE	@VCOUNT,A0,0
	CMPI	100,A0
	JRGE	fr_2
	RETS

; next byte from the DCS board in A0, or -1 once A8 frames are used up
dcsbyte:
	MOVE	@SOUNDIRQ,A0,0
	BTST	10,A0
	JRZ	dc_got
	CALLR	frame
	DSJ	A8,dcsbyte
	CLR	A0
	DEC	A0
	RETS
dc_got:
	MOVE	@DCSDATA,A0,0
	ANDI	0FFh,A0
	RETS

; a test's name at y A2
label:
	MOVI	TXTX,A1
	MOVK	WHITE,A3
	JRUC	text

; OK / BAD after the label at y A2; A4 nonzero = bad
verdict:
	MOVI	112,A1
	MOVI	s_ok,A0
	MOVK	GREEN,A3
	MOVE	A4,A4
	JRZ	text
	MOVK	1,A0
	MOVE	A0,@BT_FAIL,0
	MOVI	s_bad,A0
	MOVK	RED,A3

; string at A0 (upper case, 0 ends) at x A1, y A2 in pen A3, on both video
; pages.  Moves A1 past it; trashes A0.
text:
	MMTM	SP,A4,A5,A6,A7,A8,A9,A10
tx_char:
	MOVB	*A0,A4
	ADDK	8,A0
	ANDI	0FFh,A4
	JRZ	tx_done
	SUBI	32,A4
	MOVE	A4,A5
	SLL	6,A4
	SLL	3,A5
	SUB	A5,A4			; * 56 bits a glyph
	ADDI	font,A4
	MOVE	A2,A5
	SLL	12,A5
	MOVE	A1,A6
	SLL	3,A6
	ADD	A6,A5			; pixel address
	MOVK	7,A7
tx_row:
	MOVB	*A4,A8
	ADDK	8,A4
	MOVE	A5,A9
	MOVK	5,A10
tx_px:
	BTST	4,A8
	JRZ	tx_skip
	MOVB	A3,*A9
	MOVE	A9,A6
	ADDI	100000h,A6		; row + 256
	MOVB	A3,*A6
tx_skip:
	SLL	1,A8
	ADDK	8,A9
	DSJS	A10,tx_px
	ADDI	1000h,A5
	DSJS	A7,tx_row
	ADDK	8,A1
	JRUC	tx_char
tx_done:
	MMFM	SP,A4,A5,A6,A7,A8,A9,A10
	RETS

s_title:
	.string	"SAURIAN FRONT  WOLF BOARD TEST"
	.byte	0
s_ram:	.string	"RAM"
	.byte	0
s_cram:	.string	"COLOUR RAM"
	.byte	0
s_vram:	.string	"VIDEO RAM"
	.byte	0
s_prg:	.string	"PROGRAM ROM"
	.byte	0
s_gfx:	.string	"GRAPHICS ROM"
	.byte	0
s_cmos:	.string	"CMOS"
	.byte	0
s_snd:	.string	"SOUND BOARD"
	.byte	0
s_ok:	.string	"OK"
	.byte	0
s_bad:	.string	"BAD"
	.byte	0
s_u54:	.string	"U54"
	.byte	0
s_u63:	.string	"U63"
	.byte	0
s_u133:	.string	"U133"
	.byte	0
s_u132:	.string	"U132"
	.byte	0
s_u131:	.string	"U131"
	.byte	0
s_u130:	.string	"U130"
	.byte	0
s_u129:	.string	"U129"
	.byte	0
s_u128:	.string	"U128"
	.byte	0
s_u127:	.string	"U127"
	.byte	0
s_u126:	.string	"U126"
	.byte	0
s_pass:	.string	"ALL TESTS PASSED - RAM CLEARED"
	.byte	0
s_fail:	.string	"TEST FAILED - PRESS 1 PLAYER START"
	.byte	0

	.include "font.inc"
	.even
