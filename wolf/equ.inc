; Wolf hardware (values as proven on carn-wolf / smashwolf)
VMUX		.equ	01800000h
SWITCH		.equ	0187FF80h	; IN0 players
COINC		.equ	0187FF90h	; read IN1, write coin counters / sound reset
DIPSW		.equ	0187FFA0h	; DIP switches (bit 0 = test)
INPUTS2		.equ	0187FFB0h	; read IN2 coins, start, service ...
WDOG		.equ	0187FFB0h	; ... write watchdog
CMOSWE		.equ	01480000h	; CMOS write enable strobe
COLRAM		.equ	01880000h
DCSDATA		.equ	01680000h	; write command byte / read report byte
SOUNDIRQ	.equ	0187FFC0h	; bit 11: DCS took the byte; bit 10: 0 = byte to read
CMOSVOL		.equ	01450000h	; our volume word (the game's pages end at 0143FFFFh)
SYSCTRL		.equ	01B00000h
SYSCINIT	.equ	01880h		; video bank 1
SYSCBASE	.equ	01080h		; same without the video bank bit

DMALRSKIP	.equ	01A00000h
DMACTRL		.equ	01A00010h
DMAOFF		.equ	01A00020h
DMAX		.equ	01A00040h
DMAY		.equ	01A00050h
DMAW		.equ	01A00060h
DMAH		.equ	01A00070h
DMAPAL		.equ	01A00080h
DMACOLR		.equ	01A00090h
DMASCALE	.equ	01A000A0h	; X,Y
DMAWINDOW	.equ	01A000C0h
DMATEST		.equ	01A000E0h
DMACONF		.equ	01A000F0h

DMAGO4		.equ	0C000h		; GO | 4 bits per pixel
GFX4		.equ	02000000h	; bit offset of the packed 4bpp copy (byte 400000h)

INTENB		.equ	0C0000110h
INTPEND		.equ	0C0000120h

STACK		.equ	010FFFF0h

; port variables, above the Y-unit's RAM
VARS		.equ	01200000h
YD		.equ	01200000h	; Y-unit DMA register image (10 words)
V_YCTL		.equ	01200100h	; Y-unit control latch image
V_PROT		.equ	01200120h
V_PROTW		.equ	01200180h	; protection writes, emulated on the read
V_SND		.equ	01200140h	; last Y-unit sound latch write
V_DEFER		.equ	01200160h	; vblanks the due page flip has waited
V_TMP		.equ	01200200h	; 32-bit slot per read stub
; DCS driver
V_SQ		.equ	01200C00h	; ring of 64 calls (ends at V_PAL)
V_SHEAD		.equ	01200900h	; next free slot (bit offset in the ring)
V_STAIL		.equ	01200910h	; next call to send
V_SLOW		.equ	01200920h	; 100h | low byte still to send, 0 = none
V_SSTATE	.equ	01200930h	; board: 0 booting, 1 sent 79h, 2 settling, 3 up
V_STIME		.equ	01200940h	; vblank counter for states 0 and 2
V_VOL		.equ	01200950h	; master volume, 0-255
V_VOLPEND	.equ	01200960h	; 2 = send 55AAh, then 1 = send the volume
V_VOLBTN	.equ	01200970h	; volume buttons held: vblanks until repeat
V_VOLSTR	.equ	01200980h	; the volume screen's number, as text
V_VSHOWN	.equ	012009A0h	; volume on that screen
V_VSHELD	.equ	012009B0h	; joystick held on that screen: ticks until repeat
VOLDEF		.equ	0C0h
V_TEST		.equ	01200A20h	; 1 = test button latched on
V_SHOLD		.equ	01200A60h	; vblanks the sound queue waits after a stop
V_TBTN		.equ	01200A40h	; the button's last two vblanks
BT_FAIL		.equ	012009C0h	; board test: something was bad
BT_CRAM		.equ	012009E0h	; wrong bits found in colour RAM
BT_VRAM		.equ	01200A00h	; ... and in video RAM

; the game's own addresses come from game.inc, written per ROM set
	.include "game.inc"
V_PAL		.equ	01201000h	; 256 words: the game's palette
V_PALC		.equ	01202000h	; 256 words: what colour RAM holds
VARSLEN		.equ	3000h		; bits

FASTROM		.equ	0FF900000h	; load image of section "fast"
FASTRAM		.equ	01210000h	; where it runs
FASTWORDS	.equ	1000h
G_NEXTOBJ	.equ	01219670h	; RAM copy of FFE007B0 (next object)
