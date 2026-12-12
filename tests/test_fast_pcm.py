"""Fast PCM bank constraints and lossless level encoding."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from calliope.compiler import compile_bank, fast_levels, packed_pcm
from calliope.channel_stream import split
from calliope.furnace import Cell, FormatError, Module, Subsong, channel_list


class FastPCM(unittest.TestCase):
    def test_signed_samples(self):
        data = bytes([0, 127, 128, 255])
        self.assertEqual(packed_pcm(data, True), data)
        self.assertEqual(packed_pcm(data), bytes([128, 255, 0, 127]))

    def layout(self, slots=None, active=()):
        channels = channel_list([0x83, 3, 0x83])
        song = Subsong(60, 4, [[0] for _ in channels], [""] * len(channels), [1])
        # Silent cells exercise automatic mapping without an instrument.
        patterns = {(0, i, 0): {0: Cell(note=180)} for i in active}
        module = Module(248, "test", channels, [song], [], patterns, {}, 440, "")
        item = dict(name="test", id=1, source="test.fur")
        if slots is not None:
            item["voices"] = [dict(channel=i, slot=slot) for i, slot in slots]
        with patch("calliope.compiler.parse", return_value=module):
            data, _, _ = compile_bank(dict(version=1, songs=[item]), base_dir=".",
                                      pcm_timer=1018, fast_pcm=True)
        entry = int.from_bytes(data[10:13], "little")
        parts = int.from_bytes(data[entry+8:entry+11], "little")
        count = data[entry+11] & 31
        return list(data[parts:parts+4*count:4])

    def test_layout(self):
        self.assertEqual(self.layout([(0, "fm4")]), [4])
        self.assertEqual(self.layout(active=(1, 6, 9)), [1, 5, 8])
        slots = [(5, "pcm"), (8, "tone0"), (4, "fm1"), (9, "noise"),
                 (6, "tone2"), (7, "tone1"), (1, "fm4"), (2, "fm3"),
                 (3, "fm0"), (0, "fm2")]
        self.assertEqual(self.layout(slots), [9, 5, 1, 8, 7, 6, 4, 3, 0, 2])
        with self.assertRaisesRegex(FormatError, "at most 10"):
            self.layout(slots + [(10, "fm0")])
        with self.assertRaisesRegex(FormatError, "unsupported source/slot"):
            self.layout([(0, "noise")])
        with self.assertRaises(FormatError):
            fast_levels({"z80_schedule": True})

    def test_frequency_ranking_and_fallback(self):
        from calliope.compiler import select_levels

        defaults = fast_levels({})
        self.assertEqual(select_levels({}, defaults), defaults)
        ops = [bytes((0x37, n, 1, 2, 3, 12)) for n in range(34)]
        counts = dict.fromkeys(reversed(ops), 1)
        counts[ops[-1]] = 5
        table = select_levels(counts, defaults)
        self.assertEqual(list(table), [ops[-1], *ops[:31]])
        raw = bytes((0x14, 0)) + b"".join(op[:1] + bytes(1) + op[1:] for op in ops)
        stream = split(raw, 1, 0xff, level_codes=table)[1]
        self.assertEqual(stream, bytes(range(0x61, 0x80)) + ops[31] + ops[32] + bytes((0x60, 0xfd)))

    def test_levels(self):
        table = fast_levels({})
        for operation, code in table.items():
            commands = b"\x14\x00\x37\x00" + operation[1:]
            self.assertEqual(split(commands, 1, 0xff)[1], operation + b"\xfd")
            self.assertEqual(split(commands, 1, 0xff, level_codes=table)[1], code + b"\xfd")
