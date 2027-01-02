// BOOT.BIN Input Method Editor (IME) patch in armips syntax
// Assembled by scripts/armips_patch.py: python3 scripts/armips_patch.py --base-dir build/PSP_GAME/SYSDIR patches/ime/boot_ime_patch.asm
// RAM address = 0x08804000 + the addresses below.

.psp
.open "BOOT.BIN", "BOOT.patched.BIN", -0x80   // file offset = address + 0x80

BASE       equ 0x08804000
KeyBuf     equ 0x000EEF1E          // scratch buffer for the cleaned-up input


// ---- Lookup call site: go through the input filter first ----
.org 0x00020B60
    jal     FilterInput

// ---- List pointer (low half) moves forward by one 0x30-byte entry ----
.org 0x000200D0
    addiu   a2, a2, -0x5798      // was -0x57C8

// ---- Rewritten dictionary lookup (replaces the whole original function) ----
// a0 = lookup object, a1 = input string. Returns the number of results (stops at 200).
.org 0x00098B8C
.area 0x00098D2C-.
DictLookup:
    addiu   sp, sp, -0x1c0
    sw      s0, 0x190(sp)
    sw      s1, 0x194(sp)
    sw      s2, 0x198(sp)
    sw      s3, 0x19c(sp)
    sw      s4, 0x1a0(sp)
    sw      s5, 0x1a4(sp)
    sw      s6, 0x1a8(sp)
    sw      ra, 0x1ac(sp)
    move    s0, a0
    move    s1, a1
    move    s2, zero
    move    s3, zero
    addiu   s4, sp, 0x70
    addiu   s5, s0, 0x34
    move    a0, s1
    jal     0x000A0FDC
    nop
    move    s6, v0
@@L_98bd8:
    addiu   t0, sp, 0x30
    addiu   t1, zero, 0xd
@@L_98be0:
    sw      zero, (t0)
    addiu   t1, t1, -1
    bgtz    t1, @@L_98be0
    addiu   t0, t0, 4
    lw      t0, 8(s0)
    beqz    s3, @@L_98c00
    nop
    lw      t0, 0x18(s0)
@@L_98c00:
    sw      t0, 0x30(sp)
    lw      t0, 0x30(s0)
    sw      t0, 0x60(sp)
    sb      s3, 0x70(sp)
    sb      zero, 0x71(sp)
    addiu   t0, sp, 0x30
    sw      t0, 0x74(sp)
    sw      s1, 0x88(sp)
    sw      zero, 0x90(sp)
    move    a0, s4
    jal     0x00099BCC
    nop
    blez    v0, @@L_98c7c
    nop
@@L_98c38:
    move    a0, s4
    jal     0x00099C5C
    move    a1, s5
    blez    v0, @@L_98c7c
    nop
    beqz    s3, @@L_98c60
    lhu     t0, 8(s5)
    andi    t0, t0, 0x7f
    beq     t0, s6, @@L_98c38
    nop
@@L_98c60:
    addiu   s2, s2, 1
    addiu   s5, s5, 0x30
    slti    t0, s2, 0xc8
    bnez    t0, @@L_98c38
    nop
    b       @@L_98c8c
    nop
@@L_98c7c:
    bnez    s3, @@L_98c8c
    addiu   s3, zero, 1
    b       @@L_98bd8
    nop
@@L_98c8c:
    move    v0, s2
    lw      s0, 0x190(sp)
    lw      s1, 0x194(sp)
    lw      s2, 0x198(sp)
    lw      s3, 0x19c(sp)
    lw      s4, 0x1a0(sp)
    lw      s5, 0x1a4(sp)
    lw      s6, 0x1a8(sp)
    lw      ra, 0x1ac(sp)
    jr      ra
    addiu   sp, sp, 0x1c0
    .fill 0x00098D2C-., 0       // rest of the old function is zeroed
.endarea

// ---- Code cave: input filter ----
// Lower-cases a1 into KeyBuf, drops spaces and apostrophes, then tail-calls DictLookup.
// Returns 0 if the input is empty, has other characters, or is longer than 40.
.org 0x000E37F4
FilterInput:
    lui     t0, (BASE+KeyBuf) >> 16
    ori     t0, t0, (BASE+KeyBuf) & 0xFFFF
    move    t1, t0
    move    t2, a1
    addiu   t6, zero, 0x28
FilterLoop:
    lbu     t3, (t2)
    beqz    t3, FilterDone
    addiu   t2, t2, 1
    addiu   t6, t6, -1
FilterChar:
    bltz    t6, FilterFail
    ori     t3, t3, 0x20
    addiu   t5, zero, 0x20
    beq     t3, t5, FilterLoop
    addiu   t5, zero, 0x27
    beq     t3, t5, FilterLoop
    addiu   t4, t3, -0x61
    sltiu   t4, t4, 0x1a
    beqz    t4, FilterFail
    sb      t3, (t0)
    b       FilterLoop
    addiu   t0, t0, 1
FilterDone:
    sb      zero, (t0)
    beq     t0, t1, FilterFail
    move    a1, t1
    lui     t9, (BASE+DictLookup) >> 16
    ori     t9, t9, (BASE+DictLookup) & 0xFFFF
    jr      t9
    nop
FilterFail:
    jr      ra
    move    v0, zero

// ---- Date format strings ----
.org 0x000D9D3C
    .ascii "%02d/"
    .fill 1, 0      // was "%2d月"
.org 0x000D9D44
    .ascii "%02d"
    .fill 2, 0      // was "%2d日"
.org 0x000D9D4C
    .ascii "%04d/%02d/%02d"
    .fill 2, 0      // was "%4d年%2d月%2d日"
.org 0x000D9D5C
    .ascii "%02d/%02d"
    .fill 2, 0      // was "%2d月%2d日"
.org 0x000DA28C
    .ascii "%04d/"
    .fill 1, 0      // was "%4d年"
.org 0x000DA294
    .ascii "%02d/"
    .fill 1, 0      // was "%2d月"
.org 0x000DA29C
    .ascii "%02d"
    .fill 2, 0      // was "%2d日"
.org 0x000DA658
    .ascii "%02d/"
    .fill 1, 0      // was "%2d月"
.org 0x000DA660
    .ascii "%02d"
    .fill 2, 0      // was "%2d日"
.org 0x000DB9E8
    .ascii "%02d/%02d"
    .fill 2, 0      // was "%2d月%2d日"
.org 0x000DBC58
    .ascii "%02d/%02d"
    .fill 1, 0      // was "%d月%d日"
.org 0x000DBC68
    .ascii "%02d/%02d"
    .fill 2, 0      // was "%2d月%2d日"
.org 0x000DBFE4
    .ascii "%02d/%02d"
    .fill 2, 0      // was "%2d月%2d日"

// ---- Gender labels ----
.org 0x000D8114
    .db 0x81,0x8A,0               // female symbol
.org 0x000D8118
    .db 0x81,0x89,0               // male symbol
.org 0x000D82F0
    .db 0x81,0x89,0               // male symbol
.org 0x000D82F4
    .db 0x81,0x8A,0               // female symbol

// ---- Blood type labels: character codes from the original patch ----
.org 0x000D82FA
    .db 0x90,0x96
.org 0x000D8302
    .db 0x90,0x96
.org 0x000D830A
    .db 0x90,0x96
.org 0x000D8312
    .db 0x90,0x96

// ---- Zodiac names in English, repacked into the old string space ----
.org 0x000D8318
.area 0x000D8394-.
Zodiac_Aries:
    .asciiz "Aries" :: .align 4
Zodiac_Taurus:
    .asciiz "Taurus" :: .align 4
Zodiac_Gemini:
    .asciiz "Gemini" :: .align 4
Zodiac_Cancer:
    .asciiz "Cancer" :: .align 4
Zodiac_Leo:
    .asciiz "Leo" :: .align 4
Zodiac_Virgo:
    .asciiz "Virgo" :: .align 4
Zodiac_Libra:
    .asciiz "Libra" :: .align 4
Zodiac_Scorpio:
    .asciiz "Scorpio" :: .align 4
Zodiac_Sagittarius:
    .asciiz "Sagittarius" :: .align 4
Zodiac_Capricorn:
    .asciiz "Capricorn" :: .align 4
Zodiac_Aquarius:
    .asciiz "Aquarius" :: .align 4
Zodiac_Pisces:
    .asciiz "Pisces" :: .align 4
    .fill 0x000D8394-., 0
.endarea

.org 0x000E7E78                   // pointer table (relocations stay valid)
    .dw Zodiac_Aries
    .dw Zodiac_Taurus
    .dw Zodiac_Gemini
    .dw Zodiac_Cancer
    .dw Zodiac_Leo
    .dw Zodiac_Virgo
    .dw Zodiac_Libra
    .dw Zodiac_Scorpio
    .dw Zodiac_Sagittarius
    .dw Zodiac_Capricorn
    .dw Zodiac_Aquarius
    .dw Zodiac_Pisces

// ---- Relocations: move the three R_MIPS_26 entries to the new jal positions ----
// (.orga = raw file offset; .rel.text is not loaded at an address)
.orga 0x129684
    .word 0x00098BCC      // was 0x00098C04
.orga 0x12968C
    .word 0x00098C28      // was 0x00098C20
.orga 0x129694
    .word 0x00098C3C      // was 0x00098C98

.close
