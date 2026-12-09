"""Fast PCM bank constraints and lossless level encoding."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from calliope.compiler import fast_levels, packed_pcm
from calliope.channel_stream import split
from calliope.furnace import FormatError


class FastPCM(unittest.TestCase):
    def test_signed_samples(self):
        data = bytes([0, 127, 128, 255])
        self.assertEqual(packed_pcm(data, True), data)
        self.assertEqual(packed_pcm(data), bytes([128, 255, 0, 127]))

    def test_layout(self):
        voices = [{"slot": f"fm{i}"} for i in range(5)]
        manifest = {"songs": [{"name": "test", "voices": voices}]}
        self.assertEqual(len(fast_levels(manifest)), 32)
        voices.append({"slot": "pcm"})
        self.assertEqual(len(fast_levels(manifest)), 32)
        voices.reverse()
        with self.assertRaises(FormatError):
            fast_levels(manifest)
        with self.assertRaises(FormatError):
            fast_levels({"z80_schedule": True})

    def test_levels(self):
        table = fast_levels({})
        for operation, code in table.items():
            commands = b"\x14\x00\x37\x00" + operation[1:]
            self.assertEqual(split(commands, 1, 0xff)[1], operation + b"\xfd")
            self.assertEqual(split(commands, 1, 0xff, level_codes=table)[1], code + b"\xfd")
