"""Probe arbitrary fast PCM layouts with silent register writes in a booted NTSC ROM."""
import argparse
import ctypes
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from libretro_host import Host


def fixture(raw, base, slots):
    """Append one order. FM gates stay closed and all PSG volumes stay muted."""
    def append(data):
        offset = len(raw) - base
        raw.extend(data)
        return offset.to_bytes(3, "little")

    parts = bytearray()
    streams = [append(bytes([0xFC, 0xFF]))]
    mask = 0
    for i, slot in enumerate(slots):
        enabled = slot not in slots[:i]
        mask |= int(enabled) << i
        parts.extend((slot, 0, 0, int(enabled)))
        if slot < 5:
            # Part-specific frequency and TL shadows, then key off. No key on.
            ops = [0x36, 32 + i, 8, 0x37, 80 + i, 99, 99, 99, 15, 0x13]
        elif slot < 9:
            ops = [0x30, 1, 0x9F + 32 * (slot - 5)]
        else:
            ops = [0x32]
        streams.append(append(bytes(ops + [0xFC, 0xFD])))
    table = append(append(b"".join(streams)))
    meta = append(parts + mask.to_bytes(2, "little"))
    count = len(slots) | (128 if 9 in slots else 0)
    descriptor = (bytes([1, 0, 0, 255]) + table + bytes([255]) + meta +
                  bytes([count, 1, 0, 44, 1, 4, 3, 2, 1, 0, 2, 1, 0]))
    return int.from_bytes(append(descriptor), "little")


def check(rom, core, directory):
    raw = bytearray(rom.read_bytes())
    base = next(i for i in range(0, len(raw), 32768)
                if raw[i:i+4] == b"BGM1" and raw[i+19:i+22] == bytes([250, 3, 0]))
    layouts = [(4,), (8, 6, 5, 7), (9,), (2, 9, 0, 7)]
    # Move every hardware slot through every logical position.
    full = (9, 7, 4, 5, 8, 1, 6, 0, 3, 2)
    layouts.extend(full[k:] + full[:k] for k in range(len(full)))
    # Switch masks last. A changed slot stays dirty until a fresh note.
    layouts.append((3, 3, 4, 0))
    offsets = [fixture(raw, base, slots) for slots in layouts]
    raw.extend(bytes(-len(raw) % 32768))
    if len(raw) > 0x400000:
        raise ValueError("Need one spare ROM window for layout diagnostics")
    path = directory / "layouts.bin"
    path.write_bytes(raw)
    host = Host(core, path, directory)
    host.core.clp_zram.restype = ctypes.POINTER(ctypes.c_ubyte)
    ram = host.core.clp_zram()
    registers = {}
    boundaries = []
    writes = 0

    def trace(cycles, register, value, pc):
        nonlocal writes
        if register == 0x2A:
            writes += 1
        elif register == 0x26:
            boundaries.append(writes)
        else:
            registers[register] = value

    callback = ctypes.CFUNCTYPE(None, *([ctypes.c_uint] * 4))(trace)
    host.core.clp_chip_trace_set.argtypes = [type(callback)]
    host.core.clp_chip_trace_set(callback)

    def send(op, arg=0):
        w = ram[0x1D01]
        assert (w - ram[0x1D02]) & 255 < 16
        for index, value in enumerate(struct.pack("<BBHI", op, 1, 123, arg)):
            ram[0x1D40 + (w & 15) * 8 + index] = value
        ram[0x1D01] = (w + 1) & 255

    try:
        host.run(300)
        assert int.from_bytes(ram[0x1D10:0x1D13], "little") == base
        send(3)
        host.run(6)
        boundaries.clear()
        for slots, offset in zip(layouts, offsets):
            registers.clear()
            send(1, offset)
            host.run(16)
            assert ram[0x1F1A] == len(slots), (slots, ram[0x1F1A], ram[0x1D00:0x1D20])
            assert 1 <= ram[0x1D0A] <= 16
            order = sorted(range(len(slots)), key=lambda i: slots[i] != 9)
            assert [v & 127 for v in ram[0x1920:0x1920+len(slots)]] == [64 + 4*i for i in order]
            for i, slot in enumerate(slots):
                p = 0x1B00 + i * 16
                assert ram[p] == slot and ram[p+3] == (slot not in slots[:i])
                if slot < 5:
                    assert ram[p+5:p+8] == [32+i, 8, 0], (slots, i, ram[p:p+16])
                    assert ram[p+9:p+14] == [80+i, 99, 99, 99, 15]
                    physical = (slot // 3) * 256 + slot % 3
                    assert registers[physical + 0xA0] == 32 + slots.index(slot)
                    assert registers[physical + 0x40] == 80 + slots.index(slot)
                elif slot < 9:
                    assert ram[p+8] == 0x9F + 32 * (slot - 5)
            if len(slots) > 1 and slots[0] == slots[1]:
                send(11, 0b1110)
                host.run(3)
                assert ram[0x1B03] == 0 and ram[0x1B13] == 1
            assert ram[0x1D05] == ram[0x1D1A] == 0
            for guard in (0x1738, 0x1F78):
                assert bytes(ram[guard:guard+8]) == bytes([165]) * 8
        assert len(boundaries) > 32
        assert all(b - a == 4735 for a, b in zip(boundaries, boundaries[32:]))
        print(f"Passed {len(layouts)} layouts, all ten rotations and {len(boundaries)-32} DAC windows.")
    finally:
        host.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True)
    parser.add_argument("--core", type=Path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory() as temp:
        check(args.rom, args.core, Path(temp))
