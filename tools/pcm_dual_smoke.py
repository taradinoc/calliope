"""Check actual DAC bytes, cursor continuity and arbitration on a dual-PCM ROM."""
import argparse
import ctypes as C
from pathlib import Path
import random
import struct
from tempfile import TemporaryDirectory

from libretro_host import Host


def check(rom, core, directory, pal=False):
    raw = bytearray(rom.read_bytes())
    bank = next((i for i in range(0, len(raw) - 21, 32768)
                 if raw[i:i+4] == b'BGM1' and raw[i+21] == int(pal)), None)
    if bank is None:
        region = "PAL" if pal else "NTSC"
        raise ValueError(f"Fixture requires a ROM with a {region} bank")
    # Private descriptors and waveforms stay outside the game's bank contents.
    # Each waveform crosses its own cartridge-window boundary.
    start = (len(raw) + 32767) & ~32767
    raw.extend(bytes(start + 65536 + 1024 - len(raw)))
    if len(raw) > 0x400000:
        raise ValueError('Fixture requires two free cartridge windows')
    rng = random.Random(42)
    waves = [bytes(rng.randrange(256) for _ in range(n)) for n in (311, 379)]
    desc = []
    for i, wave in enumerate(waves):
        at = start + i*16
        address = start + (i+1)*32768 - 13
        raw[address:address+len(wave)] = wave
        desc.append(at-bank)
        for field, value in ((4,address-bank), (7,len(wave)), (10,7), (13,len(wave))):
            raw[at+field:at+field+3] = value.to_bytes(3,'little')
    # Same ROM data with no loop. Both lanes must become silent at byte 311.
    finite = start + 32
    raw[finite:finite+16] = raw[start:start+16]
    raw[finite+10:finite+16] = bytes(6)
    desc.append(finite-bank)
    waves.append(waves[0])
    path = directory / 'fixture.bin'
    path.write_bytes(raw)
    host = Host(core, path, directory, {b'genesis_plus_gx_region_detect': b'pal' if pal else b'ntsc'})
    host.core.clp_zram.restype = C.POINTER(C.c_ubyte)
    ram = host.core.clp_zram()
    output = bytearray()
    protect = [0]
    def record(time, value, pc, caller):
        output.append(value)
        if protect[0] < 0 and ram[0x1ea0] == 2:
            ram[0x1d06] = 1
            protect[0] = 4
        elif protect[0] > 0:
            protect[0] -= 1
            if not protect[0]:
                ram[0x1d06] = 0
    callback = C.CFUNCTYPE(None, *([C.c_uint]*4))(record)
    host.core.clp_trace_set.argtypes = [type(callback)]
    host.core.clp_trace_set(callback)

    def send(op, arg=0, token=0):
        w = ram[0x1d01]
        assert (w-ram[0x1d02]) & 255 < 16
        for i,v in enumerate(struct.pack('<BBHI',op,0,token,arg)):
            ram[0x1d40+(w&15)*8+i] = v
        ram[0x1d01] = (w+1)&255

    def render(voices, size):
        result = bytearray()
        for _ in range(size):
            total = 128
            for voice in voices:
                wave = waves[voice[0]]
                if voice[1] == len(wave):
                    continue
                total += wave[voice[1]] - 128
                voice[1] += 1
                if voice[0] < 2 and voice[1] == len(wave):
                    voice[1] = 7
            result.append(min(255,max(0,total)))
        return result

    voices = []
    def transition(op,arg,token,keep,starts=()):
        # Only the generation frontier is unknown. Require a single transition
        # within one FIFO depth plus command service time, and exact bytes on both sides of it.
        output.clear()
        send(op,arg,token)
        host.run(10)
        state = [v.copy() for v in voices]
        for split in range(384):
            after = [v.copy() for i,v in enumerate(state) if i in keep]
            after.extend([wave,0] for wave in starts)
            if render(after,len(output)-split) == output[split:]:
                voices[:] = after
                return
            if render(state,1)[0] != output[split]:
                break
        raise AssertionError(f'DAC mismatch at transition op={op}, token={token}, split={split}')

    try:
        host.run(300)
        send(3)
        host.run(10)
        assert int.from_bytes(ram[0x1d10:0x1d13],'little') == bank
        ram[0x1d1e] = 2
        low = desc[0] | 1<<24
        equal = desc[1] | 2<<24
        high = desc[0] | 3<<24
        transition(5,desc[0],0,[],[0])
        protect[0] = -1
        transition(4,equal,11,[0],[1])
        assert protect[0] == 0
        transition(4,low,12,[0,1])       # lower priority is rejected
        transition(4,equal,12,[1],[1])   # equal effect evicts music
        transition(5,desc[0],0,[0,1])    # both resident effects win ties
        transition(4,high,13,[1],[0])    # evict oldest resident effect
        transition(6,12,0,[1])           # survivor keeps exact phase
        transition(5,desc[1],0,[0],[1])  # music starts over an effect
        transition(5,desc[0],0,[0],[0])  # drum retrigger
        transition(2,0,int.from_bytes(ram[0x1d08:0x1d0a],'little'),[0])
        transition(6,13,0,[])
        transition(4,low,0,[],[0])
        transition(4,low,0,[0],[0])
        transition(6,0,0,[])
        transition(4,desc[2] | 1<<24,257,[],[2])
        assert not ram[0x1bcc] and not ram[0x1bec]
        transition(5,desc[0],0,[],[0])
        transition(4,desc[2] | 1<<24,258,[0],[2])
        assert sorted([ram[0x1bcc],ram[0x1bec]]) == [0,1]
        transition(3,0,0,[])
        assert ram[0x1d05] == ram[0x1d1a] == 0
        for guard in (0x1738,0x1f78):
            assert bytes(ram[guard:guard+8]) == bytes([165])*8
    finally:
        host.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rom',type=Path,required=True)
    parser.add_argument('--core',type=Path,required=True)
    parser.add_argument('--pal',action='store_true')
    args = parser.parse_args()
    with TemporaryDirectory() as temp:
        check(args.rom,args.core,Path(temp),args.pal)
    print('Dual PCM DAC and arbitration checks passed')
