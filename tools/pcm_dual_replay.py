"""Replay a BlazGen Area 1 controller tape against an instrumented Genesis Plus GX core."""
import argparse
import ctypes
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from libretro_host import Host


def watch_mixed_blocks(host, ram, rom):
    """Compare stable 64-byte runs with both source cursors in the game ROM."""
    raw = rom.read_bytes()
    output = bytearray()
    expected = []
    previous = None

    def record(time, value, pc, caller):
        nonlocal previous
        output.append(value)
        if ram[0x1EA0] or ram[0x1F11] or ram[0x1BCC] != 1 or ram[0x1BEC] != 1:
            return
        reader = host.core.clp_dac_fifo() & 255
        end = len(output) + ((ram[0x1E98] - reader) & 255)
        if previous and previous[0] == end:
            return
        cursors = [int.from_bytes(ram[p:p + 3], "little") for p in (0x1BC0, 0x1BE0)]
        current = (end, *cursors)
        if previous and all(now - before == 64 for now, before in zip(current, previous)):
            a, b = cursors
            mix = bytes(min(255, max(0, x + y - 128))
                        for x, y in zip(raw[a - 64:a], raw[b - 64:b]))
            expected.append((end, mix))
        previous = current

    callback_type = ctypes.CFUNCTYPE(None, *([ctypes.c_uint] * 4))
    callback = callback_type(record)
    host.core.clp_trace_set.argtypes = [callback_type]
    host.core.clp_trace_set(callback)

    def compare():
        # Keep the callback alive while the emulator holds the C pointer.
        host.core.clp_trace_set(type(callback)())
        blocks = [(end, mix) for end, mix in expected if end <= len(output)]
        errors = sum(64 - len(mix) + sum(x != y for x, y in zip(output[end - 64:end], mix))
                     for end, mix in blocks)
        return dict(compared_mix_bytes=64 * len(blocks), mixed_byte_errors=errors)

    return compare


def replay(core, rom, tape, check_mix):
    data = tape.read_bytes()
    if not data or len(data) % 2:
        raise ValueError("Expected a nonempty tape of little-endian 16-bit joypad masks")
    with TemporaryDirectory() as directory:
        host = Host(core, rom, Path(directory))
        try:
            host.core.clp_zram.restype = ctypes.POINTER(ctypes.c_ubyte)
            ram = host.core.clp_zram()
            host.run(300)
            host.run(1, (3,))  # Start from the title screen.
            host.run(2)
            compare = watch_mixed_blocks(host, ram, rom) if check_mix else None
            pending = 0
            overlap = [0, 0]
            for frame, (mask,) in enumerate(struct.iter_unpack("<H", data)):
                host.run(1, [i for i in range(12) if mask & (1 << i)])
                pending = max(pending, ram[0x1E80])
                if ram[0x1BCC] == ram[0x1BEC] == 1:
                    both_effects = ram[0x1BD0] == ram[0x1BF0] == 1
                    overlap[int(both_effects)] += 1
                if ram[0x1D05] or ram[0x1D1A]:
                    break
            guards = all(bytes(ram[p:p + 8]) == b"\xa5" * 8 for p in (0x1738, 0x1F78))
            report = dict(frames=frame + 1, fault=ram[0x1D05], underrun=ram[0x1D1A],
                          guards=guards, max_pending=pending, music_effect_frames=overlap[0],
                          two_effect_frames=overlap[1])
            if compare:
                report.update(compare())
            return report
        finally:
            host.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True)
    parser.add_argument("--core", type=Path, required=True)
    parser.add_argument("--check-mix", action="store_true", help="Check consecutive mixed blocks against ROM samples")
    parser.add_argument("tapes", nargs="+", type=Path)
    args = parser.parse_args()
    reports = {str(t): replay(args.core, args.rom, t, args.check_mix) for t in args.tapes}
    print(json.dumps(reports, indent=2))
    raise SystemExit(any(r["fault"] or r["underrun"] or not r["guards"] or
                         (args.check_mix and (not r["compared_mix_bytes"] or r["mixed_byte_errors"]))
                         for r in reports.values()))
