# Two-voice PCM on the Z80

Build with `make release CALLIOPE_PCM_VOICES=2` or pass `--pcm-voices 2` to
`tools/build.py`. Use the same configuration for the driver, bank preparation
and adapter. The default is the full-featured one-voice driver. Both pure Z80
builds use Timer A 1016, nominally 6658.38 Hz NTSC and 6597.65 Hz PAL. Both
sequence music on the Z80 and read samples directly from cartridge ROM.

## Playback contract

Use the existing music, PCM, SFX, stop and completion calls. A drum retriggers
the current music voice. An effect takes a free voice, even when its token
matches an existing effect. A third request competes with the lowest-priority
resident. Effects win equal-priority comparisons with music. Resident effects
win ties with incoming requests. When two equal-priority effects can be
displaced, the older one yields first.

Music controls affect the music lane. Stopping a token stops every matching
effect. Bytes already published to the FIFO play out. Completion queries
include tagged tails after a stop or steal and can conservatively report busy
until the next reader snapshot. The other lane continues at its own cursor.

The two-voice build accepts up to ten logical parts per song. Bank preparation
diagnoses excess parts by song ID. Immediate part, arrangement and group
changes work. Deferred arrangement/part changes and `clp_setTempoScale`
return false. Authored tempo changes still work. The full-featured one-voice
build supports sixteen parts and the deferred and tempo-scale controls.

## What paid for the second voice

| Compiled game banks | Songs | Effects | Maximum parts | Runtime cases checked |
|---|---:|---:|---:|---|
| BonkGen, both regions | 19 | 32 | 9 | Music PCM priority 2, group muting, held hum, token completion, power overlay, pause and resume |
| Bonk2Gen | 27 | 95 | 9 | Dense drum track, song changes, loop tokens, fade and event handling |
| BlazGen | 6 | 17 | 6 | Repeated token-zero blasts, cluster pulses, priority under contention |

Each song in this inventory has one arrangement with all authored parts
initially enabled. There were no dormant alternatives to skip on these traces.
The channel scheduler already uses the authored count. Reducing the maximum
recovered RAM for the mixer. FreqGen has no migrated game trace.

On the one-voice Area 1 weapons replay, the deferred tempo and part boundary
checks each cost about 5,684 Z80 T-states over 3,248 frames. Removing those
checks in a one-voice control moved the measured DAC rate from 6499.62 to
6501.85 Hz with the same 2979 song ticks. In BonkGen's complete elevator
ride each check cost 672 T-states. In 12,000 frames of Bonk2Gen music02 each
cost 21,028 T-states. The one-voice control spent zero cycles in either check
on both workloads. Its music02 rate moved from 6489.92 to 6490.85 Hz with
the same 12,016 ticks. Their omission makes room for code.
The same instruction profile attributed about 14.9% of time to the PCM refill
region. The consequential runtime changes were to map a bounded ROM run once,
mix several bytes between DAC polls and reserve FIFO headroom during sequencing.

## Memory and refill

The assembled image is 8192 bytes. The main code ends at $16F6 (exclusive).
The assembler checks the overlays and fixed-state boundaries. Configuration
reports 5878 bytes of main code and 525 bytes of measured extension code.

| Z80 RAM | Use |
|---|---|
| $1720–$172F | Shared descriptor fetch scratch |
| $1738–$173F and $1F78–$1F7F | Refill and main stack guards |
| $1973–$197E | Priority helper above the ten live track cursors |
| $1B00–$1B9F | Ten 16-byte logical part records after boot |
| $1BA0–$1BBD | Saturating add loop |
| $1BC0–$1BFF | Two 32-byte voice records including loop, owner, token and FIFO tail tags |
| $1C00–$1CFF | DAC FIFO and unpublished first-pass samples |
| $1D40–$1DBF | Sixteen eight-byte host command slots |

A solo source takes the copy path at authored gain. During overlap, the first
pass stages up to 64 samples in free FIFO space. The second maps the other ROM
window and publishes completed samples in groups of up to six. Each result is
`clamp(first + second - 128, 0, 255)`. Both passes split at each sample end,
loop and 32 KiB ROM boundary. Protected ROM reads wait while the DAC can consume
published bytes. There is no separate staging allocation.

## Game results

These are instrumented Genesis Plus GX runs on matched game snapshots. The
BlazGen comparison uses the same game code, bank and input. The nominal rate is
the timer setting. Effective rates below come from timestamps of actual DAC writes.

| Area 1 weapons, first 3248 frames | One voice | Two voices |
|---|---:|---:|
| Song ticks / maximum pending | 2979 / 2 | 2979 / 2 |
| Game updates / missed game frames | 3244 / 0 | 3244 / 0 |
| Worst game work, scanlines | 167 | 168 |
| Effective DAC rate | 6499.62 Hz | 6384.35 Hz |
| Two-second DAC windows | 6439–6549 Hz | 6117–6503 Hz |
| DAC interval, p95 / p99 / maximum, in timer periods | 1.50 / 1.95 / 7.68 | 1.55 / 1.95 / 8.05 |
| First small blast onset | 39.1 ms | 41.7 ms |
| First large blast onset | 24.4 ms | 34.9 ms |
| First cluster pulse onset | 23.6 ms | 37.9 ms |

Onset is elapsed time from the first observed command enqueue to the first DAC
byte that differs between two matched runs with that effect replaced by opposite
constant levels. The one- and two-voice runs each delivered 13,843 FM/PSG
writes in that segment. The interleaved BlazGen write streams differ.

The four complete Area 1 tapes (area1, weapons, auxiliary-center and auxiliary)
ran for 18,785, 18,876, 17,946 and 26,969 frames. All finished with zero
underruns, zero faults and intact stack guards. The weapons replay had 1202
frames with both music and an effect active and 270 with two effects active.
On that tape 134,656 DAC bytes from consecutive complete mixed blocks matched
an independent sum of the cartridge samples. The first 3248 frames included
8896 checked drum/small blast bytes, 6336 drum/large blast bytes, 9344
drum/cluster bytes, and 128 bytes from two copies of the small blast. A separate
contention test submitted the authored death effect over two blasts. It evicted
the older blast, and a subsequent cluster pulse yielded.

At authored levels, 1783 of 52,680 mixed samples saturated in the 3248-frame
excerpt (3.38%). The stereo captures in the validation workspace cover frames
300–899, including the first large blast. Hardware playback and listening
approval of these levels remain open.

BonkGen's full elevator ride and power overlay passed on NTSC and PAL. The
elevator hum remained active, with at most one pending tick in PAL and zero
in NTSC. The game-side handoff test also covered pause, resume, token
completion and reacquisition of the held effect.

Bonk2Gen's 12,000-frame music02 run advanced 12,016 ticks in both builds.
All 36,630 FM/PSG writes matched byte for byte. Both runs had zero underruns,
zero faults and intact guards. Two-second windows were 6421–6547 Hz with one
voice and 6393–6516 Hz with two. The token-controlled motors became silent
after replacement. Game adapter tests passed the 256-tick fade, transitions
and token rollover. The measurements apply to this matched bank and game
snapshot. The [historical music02 run](dac-song-2026-11-06.md) used a different
capture and reached higher rates.

**Strict clock acceptance remains open.** The gate requires mean rate within
0.1% of nominal and a maximum interval of two periods. Both matched builds
missed the gate. The dual build adds up to 14.3 ms to first-effect onset in the
three measured BlazGen cases. The mixer remains opt-in for hardware validation.

## Reproducing the checks

Use an instrumented core from `tools/build_trace_core.py`. Supply a game ROM
linked with this two-voice driver. For the PAL fixture use a ROM containing a
PAL bank, such as BonkGen. The fixture appends private sample data to a
temporary copy and requires two free 32 KiB cartridge windows.

```sh
python tools/adapter_test.py --pcm-voices 2
python tools/pcm_dual_smoke.py --core CORE --rom BONK_ROM
python tools/pcm_dual_smoke.py --core CORE --rom BONK_ROM --pal
python tools/pcm_dual_replay.py --core CORE --rom BLAZ_ROM --check-mix PATH/area1-weapons.u16le
```

The deterministic fixture checks every captured byte across starts in either
order, ties, steals, retriggers, repeated token zero, independent stops,
loop and finite endpoints, saturation, ROM crossings, FIFO wrap and a
protected refill. The game replay checker takes any number of Area 1 tapes.
Its optional byte comparison checks blocks where both source cursors advance
continuously across two observed frontiers. The deterministic fixture covers
the transitions between those blocks.
