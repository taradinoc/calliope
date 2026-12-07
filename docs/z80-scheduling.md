# Pure Z80 scheduling and revision 13

The resident driver accepts revision 12 and opt-in revision 13 banks. Sequencing,
FM/PSG delivery and PCM service remain on the Z80. No 68000 sequencer service is
required. Authored instruments, notes, sample data and logical musical events
are retained. This contract describes target scheduling, not recovered PCE code.

## Clock and ordered delivery

1. YM Timer B supplies the nominal 60 Hz driver clock. VBlank only polls the DAC;
   a missed video interrupt cannot lose a music tick or require a video catch-up
   burst. Timer A and the PCM conversion rate remain unchanged at timer 1016.
2. A Timer-B increment takes 16128 master clocks. NTSC alternates 55/56 increments
   with a 125/256 fractional carry; PAL alternates 54/55 with 251/256. Nominal
   rates are 59.9981 and 59.9999 Hz. Boot patches the PAL constants before READY.
   Timer register writes retain their busy/settling wait, including Nuked's
   sampled timer-load behavior.
3. Each consumed driver tick receives a fixed consumer-relative deadline, 248
   PCM samples after its clock boundary. Backlogged ticks subtract their earlier
   tick intervals; expired countdowns saturate. Refill chunk endpoints no longer
   choose the FM deadline. Changing music rates still uses fifth-Hz credit.
4. The register queue has 48 four-byte entries at 1A00..1ABF, wrapping at C0.
   An expired head stays due through ownership/PCM retries. Time eligibility is
   tested before the guards; a later head cannot inherit an expired retry.
5. A queued patch restores the saved serial ROM bank directly, with nine latch
   writes and no intervening software service. It never performs a dummy ROM
   read just to restore a bank: such a read can wait through DMA protection after
   the patch has already finished. The caller's ROM cursor is preserved.
6. PCM refills run synchronously on the main stack. FILLRUN prevents recursive
   refill calls. Saved registers and reader state allow RAM-only chip delivery
   during a refill; actual ROM reads still honor PROTECT. Busy patch/SFX contexts
   retain their delivery guards. The retired refill-stack canary remains intact.
7. Each main-loop pass services PCM, then at most one control command, then at
   most one pending music tick. Commands and ticks cannot starve each other.
   Command order, the 16-entry command ring, the 32-tick overflow fault and
   sender backpressure are retained. Gain writes serialize one physical voice
   at a time. A backlog of two music ticks no longer suppresses host commands:
   that rule could fill the command ring during a per-display fade.

## Revision 13 compiler contract

Set `"z80_schedule": true` in a manifest to request revision 13 with timer 1016.
The default remains revision 12. Hybrid/timer-1020 conversion retains revision 12
and its existing byte stream, even when the manifest carries this option.

The converter resolves the complete song, including order and loop edges, before
packing channel streams. Three implicit-FM operations supplement revision 12:

| Opcode | Operand | Meaning |
| --- | --- | --- |
| 3A | patch ID | Prepare physical operator parameters during a maximum-TL gap |
| 3B | patch ID | Commit the logical patch at its original time; validate the physical ID and otherwise perform the full upload |
| 50..53 | one raw TL | Update one operator while retaining the established sensitivity mask |

Only a patch followed by full levels, pan and a note at the same clock can use
early preparation. At most one upload is placed per clock. The interval must
have maximum TL on the old output carriers, and preparation occurs after its last
TL macro update. The driver mutes all four physical operators before changing B0,
so a new algorithm cannot expose an old non-carrier. Logical patch/levels/pan and
note events remain at their original clocks. A first loop pass retains a full
fallback when no preceding tail upload has occurred.

Physical FM state uses previously unused bytes: FMLEVELS+4 holds valid/prepared
flags (20/80), and +6 holds the installed patch ID. Dirty state after stealing or
arrangement changes rejects preparation. Gain changes skip prepared voices until
commit, preserving their physical all-muted levels. They cannot interleave a
preload between a voice's flag check and its gain writes. Songs with overlapping
physical parts retain ordinary uploads; all 16 logical voices remain supported.

The queue channel byte uses bit 7 for a compact note, bit 6 for a physical
prepatch and bit 5 for a validated short patch. Other writes retain their original
physical register/value representation. Single-TL operations retain logical state
while a blocked or dirty voice waits for its existing full restoration path.

Boot code occupies 1B00..1BFF until parts_load initializes that state page.
The one-time patch-directory loader occupies 1940..197F until channels_load
initializes all 16 cursors; its trampoline retires to RET before that overwrite.
The driver remains 8192 bytes, the PCM FIFO remains 256 bytes, and SFX/command/event
capacities are unchanged. The active main-stack guard remains at 1F78..1F7F.

## Reproduction and evidence limits

Bonk2Gen's integration records commands, hashes and measurements in
`E:/Bonk2Gen/docs/genesis-audio-runtime.md`. Its retained reference-bank comparison
passes all 27 songs, 94 effects and 25 byte-identical patches. The second-area
listening test was confirmed steady with unchanged instrument attacks. Final
NTSC/PAL emulator windows have no faults, PCM underruns or changed canaries;
Nuked checks all authored operator/control values at the measured key-ons.

These results do not establish sample-identical waveforms or stock-hardware
timing. Serial chip writes still have measurable onset spread. The generic
five-fresh-instrument burst remains above its 33 ms spread gate: the retained
pre-change driver measures about 54 ms in the same Nuked fixture, versus about
49 ms in the new driver. Its instrument-register and guard checks pass. Global
strict DAC/jitter acceptance remains open; do not replace that gate with a
fault/underrun check.

The focused converter/control suite passes 95 tests. A broader 289-test run
encountered 13 existing example-bank failures at the converter's 192-byte row
limit; executing the committed pre-change compiler against that same example
bank reproduces the failure. The additional obsolete coroutine-latch assertion
was updated to inspect the direct restore latch and passes its focused check.


## Startup fade backpressure regression

Bonk2Gen production716 reproduces a command-ring refusal during the title fade:
Start at displays300 and330, then difficulty confirmation at420. The old
pending>=2 command gate allows the16-entry ring to fill, and the game reports
"Startup audio service missing". The driver fault byte remains zero: the
failure is a refused command, not a missing song. Both BlastEm (user report)
and Genesis Plus GX reproduce the startup failure.

The fix removes that gate and retains one-command/one-tick arbitration. It does
not alter gain application, chip busy waits, PCM service, queued command order,
source fade steps or clock consumption. Carrier-only writes and other driver
experiments were not retained.

Reproduction and evidence limits: Bonk2Gen tools/test_startup_audio.py executes
ordinary controller input through the real title and difficulty frontend.
Its three cold difficulty cases and warm reset pass with no driver faults or
PCM underruns. Maximum observed command occupancy is12; pending ticks peak
at18 cold and19 warm (below the unchanged32-tick fault limit). All24 existing
startup-mode cases pass. Two separate18000-display captures of stages0:1 and3:2
have no driver fault/underrun and peak at4/5 pending ticks. These are software
emulator observations, not stock-hardware or arbitrary-overload guarantees.


## Dynamic FM groups (2026-12-01)

Kind10 selects2..5 FM resources through the same candidate selector as single
FM/tone effects. Kind7 uses that selector for PSG groups. Selection is a RAM-only
bounded scan (at most five passes across eight slots); ownership is committed
only after the complete mask and a shared context are available. A full context
pool can evict the lowest-priority active effect on another channel when no channel victim supplies a context. Equal-priority effects cannot be evicted. Older effects are evicted first among ties. Both singles and
groups now take the first inactive context. The instance's existing byte14
stores the physical FM mask or compact PSG mask; no resident state is added.

Shared candidate selection and common token/all-stop loops avoid duplicating
arbitration code. Bounded nearby branches use relative jumps; the owner/dirty
addresses use their existing1Fxx page. The low context nibble is a16-byte stride
within the four-slot1800h..183Fh table. The core ends at16FEh; group helpers end
at1A00h, below the unchanged48-record synchronization queue. Sixteen logical
parts, the256-byte PCM FIFO and both stack guards are retained.

Reproduction uses `tools/fm_group_smoke.py` against the rebuilt Bonk bank and
editor player in NTSC/PAL:128 occupancy cases per region plus exact FM
notes/levels/pan/pitch, atomic refusal, full-context and whole-group preemption,
loops, stop and guards. `tools/tone_group_smoke.py --editor-player` checks exact
PSG remapping and PCM overlap in both regions. These do not establish worst-case
PCM service deadlines or physical-hardware behavior. See `docs/authoring.md`
for the complete commands and remaining example-bank validation limitation.

## Silent FIFO publication (2026-12-02)

Bonk2Gen's blue startup tune can stall on a fresh C boot in standalone BlastEm,
while a later soft reset works. A first-input-read fixture reproduces tick65,
fault1, PCM underrun1 and six unconsumed commands. Forcing the debug argument
after neutral startup misses the failing clock phase.

`pcm_zeros` now mirrors `pcm_copy`: publish each byte through IYH, then commit
OUTW at the end of the bounded span. The old per-byte call to `pcm_publish`
cost52 clocks; `LD IYH,E` costs8. Removing that overhead lets low-headroom
refills regain the lead needed for synchronized register delivery. Every DAC
poll, zero byte, buffer size and source-owner rule is retained. The final
publication uses the existing helper. Code size and the8192-byte image stay
unchanged; seven executable bytes change.

### Reproduction and evidence limits

Run Bonk2Gen's `python -X utf8 tools/test_debug_boot_audio.py`. The standalone
fixture supplies C at the initial SGDK read, then inspects a post-path Z80
snapshot. The tune completes at181 ticks with fault/underrun0 and an empty
command ring; the actual debug music menu starts generation2 and advances118
ticks with no fault/underrun. Both cases pass twice. Existing logo, BlastEm
raster-margin, skip/warm-reset, startup-audio and host audio-bridge checks pass.
Two6000-display Genesis Plus GX scenes have zero faults/underruns and maximum
pending6/5. These are selected software-emulator paths, not arbitrary overload
or physical-hardware guarantees. No authored audio or note timing was edited.

## Bounded refill turns during gameplay

A later Bonk2Gen opening-stage report includes intermittent held notes and an
invisible-player stop. Its saved state has runtime fault3, required audio
serviceFACB and driver fault1 (pending-tick overflow), without PCM underrun.
The previous `pcm_service` loop could chase192 buffered samples indefinitely
while synchronized register delivery consumed its headroom. This starved the
main command/tick turn even though DAC polling continued.

Main/priming/frontier service now calls `pcm_work` twice at most. Ordinary
`music_yield` calls it once. DAC polling and `pcm_check_end` move into each
bounded work call, so both entry paths retain them. The existing192-byte
target and64-byte chunk are unchanged. Buffer capacities, pending-tick limit,
ownership, refusal, PCM contents and compiled note streams remain unchanged.
Only the scheduling quantum changes; the silent-fill optimization is retained.

### Reproduction and evidence limits

Bonk2Gen's `tools/test_gameplay_audio.py` reproduces the old fault at display8925
and32 pending ticks; the longest queued-clock hold is28 displays. The final
driver passes two30000-display input paths in both BlastEm and Genesis Plus GX:
no runtime/driver faults or PCM underruns across120000 displays. Maximum
pending counts are6/6 in BlastEm and8/6 in Genesis Plus GX. Longest queued-clock
holds are3/3 and5/3 displays respectively. The dense path enables the real
debug health option. Cold debug tune/music menu, title/difficulty/warm reset,
logo and life-cue checks also pass. All game/bank bytes outside the driver and
checksum remain identical; image size is unchanged. Short scheduling holds
remain measurable; this does not establish exact note onset, arbitrary overload
safety, electrical DAC timing or stock-hardware behavior. See Bonk2Gen's
`docs/genesis-audio-runtime.md` for simulation cadence and reproduction limits.

## PCM handoff safety, overlay removal and batched zero-fill

Review of revisions 103..105 identified three driver hazards and two scheduling
inefficiencies:

1. `pcm_handoff_zero` lived at `1973..197E`, inside the `1940..197F` `TRACKS`
   overlay overwritten by `channels_load` for 13..16-part songs. The neutral
   splice search is now inlined in `pcm_start` inside permanent code (`< 1700`),
   leaving `1940..197F` exclusively for the one-time `cache_patches_cold` loader.
2. `pcm_start` previously scanned `C+145..C+160` without verifying `IYH-C >= 162`.
   Under DMA `PROTECT` or the bounded two-chunk `pcm_prime`, a low FIFO could
   scan past `IYH` into stale ring bytes and advance `IYH`/`OUTW` forward.
   `pcm_start` now checks `pcm_buffered >= 162` first (skipping `pcm_prime` when
   already satisfied), primes only if needed, and skips shortening if headroom
   remains below 162.
3. `PCMSFX` is now committed at `pcm_armed` (after `pcm_descriptor` completes)
   so a `PROTECT` yield and `pcm_check_end` on a draining old source cannot clear
   the new SFX flag.
4. `pcm_zeros` batches `LD IYH,E` + `RST $08` every four bytes (`LD A,E; AND 3`)
   instead of every byte, matching `pcm_copy`'s polling cadence for arbitrary
   1..64 lengths.
5. `pcm_service` (`CALL pcm_work; RET NC; JP pcm_work`) lives in the unused
   `DIRTY` tail (`1F39..1F3F`) and `pcm_read_c` in the unused `OWNERS` tail
   (`1F29..1F2E`), avoiding redundant idle checks and keeping `code_end` at `1700`.

6. `psg_output` now calls `music_sync_psg` before `pcm_rom_guard` (reusing `E`
   instead of `PUSH`/`POP AF`, zero extra bytes), so synchronized music PSG
   writes enqueued into Z80 RAM no longer stall on 68000 VDP DMA (`PROTECT`).
   Direct `$7F11` PSG writes still honor `pcm_rom_guard`.

### Reproduction and evidence limits

`tools/pcm_owner_smoke.py`, `tools/parts_limit_smoke.py --driver out/driver.bin`
(NTSC and PAL, 16 logical parts) and `tools/adapter_test.py` pass with zero
faults, zero underruns and intact stack guards. Against the rebuilt Bonk2Gen
cartridge, a 4,000-frame World 1 boss-song (song 11) + 5-stream SFX stress test
drops from peak `PENDING = 24` to `19` (zero faults/underruns), and
`tools/test_debug_boot_audio.py`, `tools/test_startup_audio.py` (peak pending
ticks 20, max queued 11 across all four cases), 256-trial
`tools/test_pcm_handoff.py` (`payload_exact`, worst step 39, zero faults/underruns)
and 60,000-display BlastEm `tools/test_gameplay_audio.py` (`pending` 6/6, longest
queued hold 4/3 displays, zero faults/underruns) all pass. These remain selected
software-emulator observations, not stock-hardware or arbitrary-content proofs.

## Backlogged batch draining and Z80 hot-path reductions (2026-12-06)

Z80 per-PC cycle profiling of Bonk2Gen's World 1 boss fight (stage `8:0`,
song 11 plus overlapping boss/player SFX) identified a positive-feedback
thrashing loop once `PENDING >= 3` saturates `A'` to zero, alongside four
high-frequency CPU bottlenecks:

1. **Batch-drain expired `music_sync` queues:** When `A' == 0` mid-tick,
   `music_sync_arm` previously armed `IYL = 1` and `music_sync_enqueue` polled
   `RST $08` immediately, draining each register write in its own
   `music_sync_dac` entry/exit and resetting `SYNCOWNER = 255` on every write.
   `music_sync_arm` now leaves `IYL = 0` when `A' == 0` so all writes of a
   backlogged tick accumulate in `SYNCQ`; `music_sync_kick` (at `19F3..19FC`,
   called from `music_sync_restore`, `music_sync_room` when full, and
   `music_sync_flush`) arms `IYL = 1` + `RST $08` once per batch. On-time
   ticks (`A' > 0`) retain identical arming and deadlines.
2. **Inline Timer-B check in `dac_tick`:** `dac_tick` now executes `RRA; CALL
   C,frame_signal` directly (using the previously unused `$002F` byte) instead
   of `CALL timer_b_probe`, saving 18 T-states per DAC sample (~1,900 T/frame).
3. **Hoist batch guards and compact YM writes in `music_sync_drain`:**
   `PATCHBUSY`/`CONTEXT` and `pcm_buffered >= 32` are checked once per due
   batch (when `SYNCOWNER == 255`, preserving time-eligibility-before-guards)
   and re-armed after `patch_transfer` (`music_sync_reset_owner`). YM port
   writes use `LD (HL),D; INC L; LD (HL),E` (`HL = $4000/$4002`), saving both
   cycles and code bytes.
4. **Unroll silent FIFO fill and `fetch_copy`, hoist `fetch` DAC poll:**
   `pcm_zeros` writes four `$80` bytes per `LD IYH,A; RST $08` poll using
   `LD (HL),D; INC L`; `fetch_copy` copies 12 bytes in two 6-byte groups
   between `PROTECT` checks; `RST $08` moves from every RAM-cached `fetch` hit
   to once per opcode in `decode` (and the redundant `RST $30` in
   `decode_normal` is removed). `code_end` is `16FEh` (`<= 1700h`); the
   8192-byte image, 48-entry sync queue, 256-byte FIFO and stack guards are
   unchanged.

### Reproduction and evidence limits

- Calliope `tools/pcm_owner_smoke.py`, `tools/parts_limit_smoke.py --driver
  out/driver.bin` (NTSC, 16 voices) and `tools/adapter_test.py` pass with zero
  faults and zero underruns.
- Bonk2Gen stage `8:0` (3,000 frames, scripted play): peak `PENDING` drops from
  8 to 3 in both Genesis Plus GX and BlastEm; frames with `PENDING >= 3` drop
  from 85 to 3 (Genesis Plus GX) and 81 to 3 (BlastEm), zero faults/underruns.
- Bonk2Gen stage `8:0` heavy continuous-action stress (3,000 frames, 165-196
  SFX): peak `PENDING` drops from 17 to 4 (Genesis Plus GX) and 15 to 3
  (BlastEm); frames with `PENDING >= 5` drop from 213/203 to 0/0, zero
  faults/underruns.
- Bonk2Gen `tools/test_startup_audio.py` passes all four cases (peak `PENDING`
  6-8, max queued 3-5, down from 20/11); `tools/test_pickup_audio.py`,
  `tools/test_life_audio.py`, `tools/test_elevator_audio.py` and 60,000-display
  BlastEm `tools/test_gameplay_audio.py` (`pending` 4/4, longest queued hold
  4/2 displays, zero faults/underruns) all pass.
- These are software-emulator observations on selected scripts, not
  stock-hardware timing proofs or guarantees against arbitrary overload.

## Rev-13 stream compaction, SFX-context sync deferral and 8x PCM copy (2026-12-06)

Key-on timestamp tracing across Bonk2Gen's World 1 boss song (song 11) loop
point (Order 8 -> Order 1, the densest order in the song) showed that an FM
SFX burst overlapping Order 1 could still stretch a 6-frame (100 ms) beat to
8.06 frames (134 ms) and snap back to 3.47 frames (58 ms), driven by three
remaining hotspots:

1. **Compact 2-operator TL updates and deduplicate unchanged pan (`music_schedule.py`):**
   In song 11, all 1,186 `0x37` level opcodes changed only 2 operators (and
   94.7% of Order 1 `0x16` pan writes repeated the same value). Revision-13
   scheduling now emits two `0x50..0x53` single-operator writes when 1 or 2
   operators change with an unchanged sensitivity mask, and suppresses
   redundant `0x16` pan writes on unique FM parts (resetting at loop entry and
   on `0x10`/`0x3B`). This shrinks Bonk2Gen's compiled bank by 40,192 bytes
   (582,344 -> 542,152) and removes ~3,500 redundant YM writes in song 11.
2. **Defer `music_sync_dac` while `CONTEXT != 0` (`music_registers.i80`, `fm_sfx.i80`):**
   When `fm_sfx_tick` is active (`CONTEXT == 1`), `music_sync_due` now sets
   `IYL = 0` (`music_sync_defer`) instead of retrying `IYL = 1` on every DAC
   sample, and `fm_sfx_tick` tail-calls `music_sync_kick` after clearing
   `CONTEXT = 0`.
3. **Unroll `pcm_copy` to 8x `LDI` (`pcm.i80`):**
   Cuts per-chunk loop/poll overhead during active PCM; cold `pcm_start` field
   copies use `LDIR` to keep `code_end` at `16FDh` (`<= 1700h`).

### Reproduction and evidence limits

- Calliope `tests/test_music_schedule.py` (7 tests, including 2-operator TL
  compaction and pan deduplication), `tools/pcm_owner_smoke.py`,
  `tools/parts_limit_smoke.py --driver out/driver.bin` (NTSC) and
  `tools/adapter_test.py` pass with zero faults/underruns.
- Bonk2Gen stage `8:0` heavy continuous-action stress (3,000 frames, 165 SFX):
  peak `PENDING` drops to `2` with `0` frames `>= 3` (`avg` 0.050 in Genesis
  Plus GX, 0.045 in BlastEm, zero faults/underruns). Across the loop point
  and FM-SFX burst (`f=2379..2415`), every 6-frame beat measures 5.81-6.16
  frames (97-103 ms) instead of 3.47-8.06 frames (58-134 ms).
- Bonk2Gen `tools/test_startup_audio.py` (peak `PENDING` 3-6, max queued 3),
  `tools/test_pickup_audio.py`, `tools/test_life_audio.py` and
  `tools/test_elevator_audio.py` all pass. These remain software-emulator
  observations on selected scripts, not stock-hardware proofs.
