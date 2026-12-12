"""Linked-bank validation must distinguish size, alignment and range failures."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from consumer import finalize


class Finalize(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
    def tearDown(self):self.tmp.cleanup()
    def fixture(self,address=32768,size=None,bank_size=64):
        bank=bytearray(bank_size);bank[:4]=b'BGM1';bank[4]=13;bank[19:21]=(1016).to_bytes(2,'little')
        self.bank=bytes(bank);(self.root/'bank.bin').write_bytes(bank)
        self.config=self.root/'config.json';self.config.write_text(json.dumps(dict(hybrid=False,pcm_timer=1016,region='ntsc')))
        self.symbols=self.root/'symbol.txt';self.symbols.write_text(f'{address:08x} T clp_bank\n')
        data=bytearray(address+bank_size if size is None else size)
        if address<len(data):data[address:min(len(data),address+bank_size)]=bank[:len(data)-address]
        self.rom=self.root/'rom.bin';self.rom.write_bytes(data)
    def reject(self,message):
        before=self.rom.read_bytes()
        with self.assertRaisesRegex(ValueError,message):finalize(self.rom,self.symbols,self.config,'clp_bank')
        self.assertEqual(self.rom.read_bytes(),before)
    def test_cartridge_size_reports_actual_limit_and_excess(self):
        self.fixture(size=0x400000+512);self.reject('4,194,816 bytes.*4,194,304 bytes.*512 bytes')
    def test_unaligned_bank_reports_address_and_required_alignment(self):
        self.fixture(address=32769);self.reject('0x008001.*32,768 bytes')
    def test_header_outside_rom_reports_range(self):
        self.fixture(size=32768+16);self.reject('header.*0x008000..0x008020.*32,784-byte')
    def test_whole_bank_outside_rom_reports_excess(self):
        self.fixture(size=32768+32);self.reject('bank clp_bank.*64 bytes.*32 bytes')
    def test_mismatched_level_dictionary_rejected_before_checksum(self):
        self.fixture()
        config = json.loads(self.config.read_text())
        config["level_dictionary"] = [[i, 1, 2, 3, 15] for i in range(32)]
        self.config.write_text(json.dumps(config))
        self.reject("Missing driver symbol")
        self.symbols.write_text(self.symbols.read_text() + "00001000 T clp_driver\n")
        self.reject("level dictionary does not match")
        data = bytearray(self.rom.read_bytes())
        data[0x2a00:0x2aa0] = b"".join(map(bytes, config["level_dictionary"]))
        self.rom.write_bytes(data)
        finalize(self.rom, self.symbols, self.config, "clp_bank")

    def test_valid_bank_still_finalizes_header_and_checksum(self):
        self.fixture();finalize(self.rom,self.symbols,self.config,'clp_bank');data=self.rom.read_bytes()
        self.assertEqual(data[32768:],self.bank);self.assertEqual(int.from_bytes(data[0x1a4:0x1a8],'big'),len(data)-1)
        self.assertEqual(int.from_bytes(data[0x18e:0x190],'big'),sum(int.from_bytes(data[i:i+2],'big') for i in range(0x200,len(data),2))&65535)


if __name__=='__main__':unittest.main()
