# Calliope

Calliope is a Genesis / Mega Drive sound driver, Furnace bank converter and
desktop bank editor. It plays FM, PSG and PCM music and prioritized effects.
The default driver supports arrangements, external events and one PCM voice.
The [two-voice Z80 build](docs/dual-pcm.md) mixes drums and effects.

## First build

Install Python 3.10+, SGDK and SGDK's Java runtime requirement. Linux and WSL
also need native SGDK tools; see the [Linux setup](docs/integration.md).
Set `GDK` to your SGDK directory, then run from this checkout:

```text
python tools/build.py
```

Use `--sgdk PATH` to override `GDK`, `--region pal` for PAL, or `--hybrid` for
68000 sequencing with higher-rate PCM. Open `audition/out/rom.bin` in an emulator.
A replays Green Hill Zone; B stops; C plays an FM effect. UP selects Elevator,
LEFT plays PSG ring, RIGHT plays PCM, and START holds DMA stress.

For a small starting point using original synthetic assets, build
[examples/minimal](examples/minimal/README.md). New and existing SGDK projects
can use the incremental Make integration: see the [consumer guide](docs/integration.md),
including migration instructions for existing Calliope consumers.
See [incremental consumer builds](docs/incremental-build.md) for dependencies,
missing-output recovery, and idle-build guarantees.
No JDK is required by this default workflow; the optional rescomp extension
still requires one to build.

## Bank editor

Install the source editor's dependencies and launch it:

```text
python -m pip install -r editor/requirements.txt
python tools/calliope_editor.py examples/bank.json
```

The editor edits bank manifests, inspects Furnace/WAV resources, validates and
compiles banks, and previews the actual driver with overlapping effects.
Windows standalone packages include Python, Qt, a preview emulator and player
ROM templates. See [editor instructions](docs/editor.md) and
[standalone instructions](docs/editor-standalone.md).

## Documentation

- [Integration and migration](docs/integration.md): one Make include, build modes and DMA.
- [Authoring](docs/authoring.md): manifests, supported Furnace behavior and sound allocation.
- [Arrangements and API](docs/arrangements.md): parts, groups, boundaries and cues.
- [Karaoke example](examples/karaoke/README.md): timed events and display synchronization.
- [Current limitations](docs/status.md) and [hybrid architecture](docs/hybrid.md).
- [Maintainer validation](docs/maintenance.md) and [release preparation](docs/releasing.md).

Pure Z80 is the default, with approximately 6.66 kHz NTSC PCM; hybrid uses
approximately 13.32 kHz. Neither mode has completed physical hardware acceptance.
Known scheduling, DAC timing and PAL stress limits remain; see the current
limitations before choosing a mode. Windows and native Linux tools under WSL
have verified ROM builds. macOS builds remain unverified.

## License and release status

Original Calliope code is [MIT licensed](LICENSE), copyright 2026 Tara McGrew.
Third-party components and supplied example assets have separate terms:
see [notices](THIRD_PARTY.md) and [asset inventory](examples/ASSETS.md).
The source and Windows editor archives are release candidates. Publication
requires resolving the items in [release preparation](docs/releasing.md).

## Fast dual PCM on NTSC

Set these variables before including the SGDK and Calliope makefiles.

```make
CALLIOPE_REGION := ntsc
CALLIOPE_HYBRID := 0
CALLIOPE_PCM_VOICES := 2
CALLIOPE_FAST_PCM := 1
```

The default remains the general driver. Fast PCM uses Timer A = 1018
(8,877.84 Hz), a 256-byte FIFO and a signed saturating mixer. Timer B
budgets 4,735 DAC writes every 32 ticks. Late writes can bunch together.
The sequencer sends common FM operations directly to the chip. The fast
profile reserves opcodes $60 through $7F for FM level changes. When
`CALLIOPE_BANK` is set, the build counts each combination of four operator
levels and the operator mask across the compiled song orders. The 32 most
frequent combinations take one byte each instead of six. Ties use byte
order. The count includes repeated orders before pattern sharing and
excludes sound effects. Playback uses the existing 160-byte Z80 table.

The build assembles a private copy of the table and verifies it against
the linked driver. See `level_dictionary`, `level_commands` and
`level_shortcuts` in `bank.json` for the selected rows and coverage.
Rebuild the driver and bank together. Regional banks sharing a driver
must use the same table. Standalone conversions and drivers built without
a bank retain `driver/levels.i80`, which also fills unused entries.

Each song can use one to ten logical parts in any order. Omit `voices` to
map active channels automatically, or assign FM, tone, noise and PCM slots
explicitly. Silent slots need no placeholder. Parts may share a slot in
mutually exclusive arrangements. Part masks follow manifest order.
FM register writes use the physical slot while the sequencer retains pitch,
gate and operator levels per logical part. The timer runs outside part RAM.
More active parts and denser events still cost more Z80 time.

Scheduled streams, PAL and looping samples are unsupported. Each converted sample must be
smaller than 64 KiB and start on a 64-byte boundary. Conversion checks
these constraints. For standalone conversion use `--mode fast --pcm-voices 2`.
Use the standard profile for looping samples.

Run `python tools/fast_layout_smoke.py --rom <fast-rom> --core <trace-dll>`
with an NTSC ROM that starts Calliope and idles at its title. This checks
sparse, reordered, shared and ten-part layouts with silent register probes
in a temporary ROM. Profile the intended bank and gameplay separately.
