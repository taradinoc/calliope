"""Prepare bank sources and verify a linked SGDK cartridge."""

import argparse
import json
from pathlib import Path
import re
from clpconvert import atomic, compile_cached


def prepare_bank(manifest, output, region, hybrid, symbol, pcm_voices=1, fast_pcm=False, *, optimize_levels=False):
    if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", symbol):
        raise ValueError("Bank symbol must be a C identifier")
    output = Path(output)
    data, report, header, _ = compile_cached(
        manifest, region, output / "cache", "fast" if fast_pcm else "hybrid" if hybrid else "z80", pcm_voices,
        optimize_levels=optimize_levels,
    )
    outputs = {
        (output / name).resolve()
        for name in ("bank.bin", "bank.s", "audio.h", "clp_ids.h", "bank.json")
    }
    if outputs.intersection(Path(name).resolve() for name in report["dependencies"]):
        raise ValueError(
            "Generated bank outputs would overwrite an input; use a separate build directory"
        )
    assembly = [".section .rodata", ".balign 32768", ".global " + symbol, symbol + ":"]
    assembly += [
        ".byte " + ",".join(map(str, data[i : i + 32])) for i in range(0, len(data), 32)
    ]
    declarations = (
        "/* Generated; edit the manifest and rebuild. */\n#pragma once\n"
        "#include <genesis.h>\nextern const u8 "
        + symbol
        + "["
        + str(len(data))
        + "];\n"
    )
    for name, content in (
        ("bank.bin", data),
        ("bank.s", ("\n".join(assembly) + "\n").encode()),
        ("audio.h", declarations.encode()),
        ("clp_ids.h", header.encode()),
        ("bank.json", (json.dumps(report, indent=2) + "\n").encode()),
    ):
        atomic(output / name, content)
    return report


def finalize(rom, symbols, config, symbol):
    settings = json.loads(Path(config).read_text())
    match = re.search(
        r"^([0-9a-fA-F]+)\s+\w\s+" + re.escape(symbol) + r"$",
        Path(symbols).read_text(),
        re.M,
    )
    if not match:
        raise ValueError("Missing bank symbol: " + symbol)
    address = int(match[1], 16)
    path = Path(rom)
    data = bytearray(path.read_bytes())
    if len(data) > 0x400000:
        raise ValueError(
            f"{path}: cartridge ROM is {len(data):,} bytes; exceeds the "
            f"4 MiB limit (4,194,304 bytes) by {len(data) - 0x400000:,} bytes"
        )
    if address % 32768:
        raise ValueError(
            f"{path}: bank {symbol} at 0x{address:06X} is not aligned to 32,768 bytes"
        )
    if address + 32 > len(data):
        raise ValueError(
            f"{path}: bank {symbol} header at 0x{address:06X}..0x{address + 32:06X} "
            f"is outside the {len(data):,}-byte cartridge ROM"
        )
    if data[address : address + 4] != b"BGM1" or data[address + 4] not in (12, 13) or data[address + 5]:
        raise ValueError("Linked bank revision mismatch")
    if data[address + 4] == 13 and settings.get("hybrid"):
        raise ValueError("Scheduled bank requires the pure Z80 driver")
    if (
        int.from_bytes(data[address + 19 : address + 21], "little")
        != settings["pcm_timer"]
    ):
        raise ValueError("Linked bank PCM timer mismatch")
    if data[address + 21] != int(settings["region"] == "pal"):
        raise ValueError("Linked bank region mismatch")
    # Compare the whole linked bank, not just its signature, to detect stale links.
    bank = (Path(config).parent / "bank.bin").read_bytes()
    if address + len(bank) > len(data):
        raise ValueError(
            f"{path}: bank {symbol} at 0x{address:06X} is {len(bank):,} bytes; "
            f"extends past the cartridge ROM by {address + len(bank) - len(data):,} bytes"
        )
    if data[address : address + len(bank)] != bank:
        raise ValueError("Linked bank contents differ from the prepared bank")
    if "level_dictionary" in settings:
        driver = re.search(r"^([0-9a-fA-F]+)\s+\w\s+clp_driver$", Path(symbols).read_text(), re.M)
        if not driver:
            raise ValueError("Missing driver symbol: clp_driver")
        offset = int(driver[1], 16) + 0x1A00
        expected = b"".join(bytes(row) for row in settings["level_dictionary"])
        if len(expected) != 160 or data[offset:offset + 160] != expected:
            raise ValueError(f"Linked driver level dictionary does not match bank {symbol}")
    if len(data) % 2:
        raise ValueError("Cartridge ROM has odd length")
    data[0x1A4:0x1A8] = (len(data) - 1).to_bytes(4, "big")
    checksum = (
        sum(int.from_bytes(data[i : i + 2], "big") for i in range(0x200, len(data), 2))
        & 65535
    )
    data[0x18E:0x190] = checksum.to_bytes(2, "big")
    atomic(path, data)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--rom", type=Path, required=True)
    p.add_argument("--symbols", type=Path, required=True)
    p.add_argument("--config", type=Path, required=True)
    p.add_argument("--symbol", default="clp_bank")
    a = p.parse_args()
    try:
        finalize(a.rom, a.symbols, a.config, a.symbol)
    except (ValueError, OSError) as error:
        p.exit(1, "calliope: " + str(error) + "\n")


if __name__ == "__main__":
    main()
