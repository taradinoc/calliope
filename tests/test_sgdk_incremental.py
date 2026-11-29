"""Build a real generic SGDK consumer, including same-build resource headers."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
from sgdk_make import adapt

ROOT = Path(__file__).resolve().parents[1]
SDK = Path(os.environ.get('GDK', 'D:/sgdk'))


@unittest.skipUnless((SDK/'bin/make.exe').exists(), 'Windows SGDK required')
class SgdkIncremental(unittest.TestCase):
    def test_resources_configuration_and_idle_cartridge(self):
        self.exercise('OUT')

    def test_failed_audio_edit_does_not_publish_a_stale_cartridge(self):
        with tempfile.TemporaryDirectory(prefix='sgdk failed audio ') as directory:
            root=Path(directory);shutil.copytree(ROOT/'examples/minimal/audio',root/'audio')
            (root/'src').mkdir();(root/'res').mkdir()
            source=root/'src/main.c';source.write_bytes((ROOT/'examples/minimal/src/main.c').read_bytes())
            (root/'Makefile').write_text('GDK := '+SDK.as_posix()+'\nCALLIOPE_HOME := '+ROOT.as_posix()+'\nCALLIOPE_BANK := audio/manifest.json\ninclude $(CALLIOPE_HOME)/make/sgdk.mk\ninclude $(CALLIOPE_HOME)/make/calliope.mk\n')
            def build():
                return subprocess.run([str(SDK/'bin/make.exe'),'release','-j4'],cwd=root,capture_output=True,text=True,timeout=120)
            result=build();self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            rom=root/'out/rom.bin';before=rom.read_bytes();stamp=rom.stat().st_mtime_ns
            manifest=root/'audio/manifest.json';original=manifest.read_bytes();time.sleep(1.1)
            manifest.write_text('{"version":1,"songs":[{"id":1,"name":"broken","source":"missing.fur"}]}')
            source.touch()
            result=build();self.assertNotEqual(result.returncode,0)
            self.assertNotIn('KeyError',result.stdout+result.stderr)
            self.assertEqual(rom.read_bytes(),before)
            self.assertEqual(rom.stat().st_mtime_ns,stamp)
            self.assertFalse((root/'out/calliope/configure.stamp').exists())
            manifest.write_bytes(original)
            result=build();self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_out_dir_layout(self):
        self.exercise('OUT_DIR')

    def exercise(self, output_variable):
        with tempfile.TemporaryDirectory(prefix='sgdk consumer ') as directory:
            root = Path(directory)
            shutil.copytree(ROOT/'examples/minimal/audio', root/'audio')
            (root/'src').mkdir();(root/'res').mkdir()
            source = (ROOT/'examples/minimal/src/main.c').read_text()
            (root/'src/unrelated.c').write_text('int unrelated_probe(void) { return 3; }\n')
            (root/'src/main.c').write_text('#include "res/data.h"\n#include "expected.h"\n_Static_assert(sizeof(fixture_data)==EXPECTED_BYTES,"stale resource header");\n'+source)
            (root/'expected.h').write_text('#define EXPECTED_BYTES 32\n')
            (root/'res/data.res').write_text('BIN fixture_data "data.bin" 2\n')
            (root/'res/data.bin').write_bytes(bytes(range(32)))
            integration = '$(CALLIOPE_HOME)/make/sgdk.mk'
            if output_variable == 'OUT_DIR':
                sdk = (SDK/'makefile.gen').read_text().replace('OUT := out', 'OUT_DIR := out/release').replace('$(OUT)', '$(OUT_DIR)')
                (root/'sdk.mk').write_text(adapt(sdk))
                # Model the matching boot include used by an OUT_DIR SDK.
                (root/'src/boot').mkdir()
                boot=(SDK/'src/boot/sega.s').read_text().replace('out/rom_head.bin','out/release/rom_head.bin')
                (root/'src/boot/sega.s').write_text(boot)
                integration = 'sdk.mk'
            (root/'Makefile').write_text('GDK := '+SDK.as_posix()+'\nCALLIOPE_HOME := '+ROOT.as_posix()+'\nCALLIOPE_BANK := audio/manifest.json\ninclude '+integration+'\ninclude $(CALLIOPE_HOME)/make/calliope.mk\n')
            def build():
                result = subprocess.run([str(SDK/'bin/make.exe'), 'release', '-j4'], cwd=root, capture_output=True, text=True, timeout=120)
                self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
                return result.stdout+result.stderr
            build()
            self.assertTrue((root/'out/rom.bin').exists())
            self.assertTrue((root/'out/symbol.txt').exists())
            before = {p: p.stat().st_mtime_ns for p in root.rglob('*') if p.is_file()}
            idle = build()
            self.assertNotIn('python', idle.lower())
            self.assertEqual(before, {p: p.stat().st_mtime_ns for p in before})
            # Rechecking unchanged audio inputs must not force another link.
            rom=root/('out/release/rom.out' if output_variable=='OUT_DIR' else 'out/rom.out')
            linked=rom.stat().st_mtime_ns
            time.sleep(1.1);(root/'audio/manifest.json').touch()
            self.assertIn('configure.py',build())
            self.assertEqual(rom.stat().st_mtime_ns,linked)
            self.assertNotIn('python',build().lower())
            # Bootstrap edges must not make every object consume bank headers.
            objects=root/('out/release/src' if output_variable=='OUT_DIR' else 'out/src')
            unrelated=(objects/'unrelated.o').stat().st_mtime_ns
            for header in ('audio.h','clp_ids.h'):
                previous=(objects/'main.o').stat().st_mtime_ns
                time.sleep(1.1)
                path=root/'out/calliope'/header
                path.write_text(path.read_text()+'\n')
                build()
                self.assertGreater((objects/'main.o').stat().st_mtime_ns,previous)
                self.assertEqual((objects/'unrelated.o').stat().st_mtime_ns,unrelated)
                self.assertNotIn('python',build().lower())
            time.sleep(1.1)
            (root/'res/data.bin').write_bytes(bytes(range(64)))
            (root/'expected.h').write_text('#define EXPECTED_BYTES 64\n')
            build()  # Fails at compile time if rescomp's old header was cached.
            resource_dep = 'out/release/res/data.d' if output_variable == 'OUT_DIR' else 'out/res/data.d'
            for name in ('res/data.h', resource_dep):
                (root/name).unlink();build()
                self.assertTrue((root/name).exists())
            time.sleep(1.1);(root/'src/main.c').touch()
            build()  # Resource assembly/depfiles must survive unrelated C builds.
            self.assertNotIn('python', build().lower())
            # Removing a source must remove its object from the retained response.
            extra = root/'src/extra.c';extra.write_text('int unused_probe(void) { return 7; }\n')
            build()
            response = root/('out/release/cmd_' if output_variable == 'OUT_DIR' else 'out/cmd_')
            self.assertIn('extra.o', response.read_text())
            extra.unlink();build()
            self.assertNotIn('extra.o', response.read_text())
            self.assertNotIn('python', build().lower())


if __name__ == '__main__':unittest.main()
