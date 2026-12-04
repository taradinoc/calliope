"""Trace relocatable FM groups against every occupied-channel mask on the Z80."""
import argparse,ctypes as C,json,struct,tempfile
from pathlib import Path
from libretro_host import Host
ROOT=Path(__file__).resolve().parents[1]

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--rom',type=Path,required=True);ap.add_argument('--driver',type=Path,required=True)
    ap.add_argument('--pal',action='store_true');ap.add_argument('--consumer-title',action='store_true');ap.add_argument('--editor-player',action='store_true')
    ap.add_argument('--editor-assets',type=Path,default=ROOT/'editor/assets');a=ap.parse_args()
    raw=bytearray(a.rom.read_bytes());base=raw.index(b'BGM1');u24=lambda p:int.from_bytes(raw[p:p+3],'little')
    table=base+u24(base+13);entries=range(table,table+raw[base+7]*16,16)
    pcm=next(p for p in entries if raw[p+2]==1 and u24(p+7)>=8192)
    scratch=base+u24(pcm+4);cursor=scratch
    def put(data):
        nonlocal cursor
        p=cursor;raw[p:p+len(data)]=data;cursor+=len(data);return p
    def descriptor(kind,mask,stream,loop=False):
        address=put(stream)-base
        return put(struct.pack('<HBB',600,kind,2)+address.to_bytes(3,'little')+bytes((mask,))+(address if loop else 0).to_bytes(3,'little')+bytes(5))-base
    blockers={mask:descriptor(8,mask,bytes((0,255,255)),True) for mask in range(1,32)}
    hold=bytes((0,255,255))
    noise_pair=descriptor(5,128,hold,True)
    tone_group=descriptor(7,2,hold,True)
    psg_blockers=[descriptor(6,mask,hold,True) for mask in (1,2,4,8)]
    single_fm=descriptor(2,16,hold,True)
    groups={}
    for count in range(2,6):
        stream=bytearray()
        for voice in range(count):
            stream+=bytes((0x10,voice,0,0x37,voice,20+voice,30+voice,40+voice,50+voice,15,0x16,voice,0xc0,0x11,voice))+(0x2200+voice*32).to_bytes(2,'little')
        stream+=bytes((0,60))
        for voice in range(count):stream+=bytes((0x36,voice))+(0x2201+voice*32).to_bytes(2,'little')
        stream+=bytes((0,2))
        for voice in range(count):stream+=bytes((0x13,voice))
        stream+=bytes((0,2,255));groups[count]=descriptor(10,count,stream)
    loop_group=put(raw[base+groups[3]:base+groups[3]+16])-base
    raw[base+loop_group+8:base+loop_group+11]=raw[base+loop_group+4:base+loop_group+7]
    assert cursor-scratch<8192
    if a.editor_player:
        from calliope.editor.preview import make_rom
        bank=raw[base:];bank[21]=int(a.pal)
        raw,_=make_rom(bank,a.editor_assets,'pal' if a.pal else 'ntsc','z80')
    needle=a.driver.read_bytes()[0x38:0x50]
    with tempfile.TemporaryDirectory(prefix='fm-group-') as temp:
        output=Path(temp);rom=output/'test.bin';rom.write_bytes(raw)
        h=Host(ROOT/'out/trace-core/build/calliope_trace.dll',rom,output,{b'genesis_plus_gx_region_detect':b'pal' if a.pal else b'ntsc'})
        notes=[];writes=[];high=[0]*6;tl=[[0]*4 for _ in range(6)];pan=[0]*6;frequency=[0]*6
        def record(cycles,register,value,pc):
            port=register>>8;reg=register&255
            if port>1:return
            slot=port*3+(reg&3)
            if 0xa4<=reg<=0xa6:high[slot]=value
            elif 0xa0<=reg<=0xa2:frequency[slot]=(high[slot]<<8)|value;writes.append((slot,frequency[slot]))
            elif 0x40<=reg<=0x4e and reg&3<3:tl[slot][(reg-0x40)//4]=value
            elif 0xb4<=reg<=0xb6:pan[slot]=value
            elif port==0 and reg==0x28 and value&0xf0:
                key=value&7;slot=key if key<3 else key-1;notes.append((slot,frequency[slot],tuple(tl[slot]),pan[slot]))
        cb=C.CFUNCTYPE(None,C.c_uint,C.c_uint,C.c_uint,C.c_uint)(record);h.core.clp_chip_trace_set.argtypes=[type(cb)];h.core.clp_chip_trace_set(cb)
        def snap():
            state=bytearray(h.save());offset=state.find(needle)-0x38;assert offset>=0;return state,offset
        def ram():
            state,offset=snap();return state[offset:offset+8192]
        def command(op,arg=0,token=0):
            state,offset=snap();w=state[offset+0x1d01];p=offset+0x1d40+(w&15)*8
            state[p:p+8]=struct.pack('<BBHI',op,0,token,arg);state[offset+0x1d01]=(w+1)&255;h.load(bytes(state));h.run(5)
            assert ram()[0x1d01]==ram()[0x1d02]
        def play(desc,priority,token):command(9,desc|(priority<<24),token)
        def owned(token):
            r=ram();instances=[i+1 for i in range(4) if r[0x1800+16*i] and int.from_bytes(r[0x1804+16*i:0x1806+16*i],'little')==token]
            return [i for i in range(9) if r[0x1f20+i] in instances] if instances else []
        def token_present(token):
            r=ram();return any(r[p] and int.from_bytes(r[p+4:p+6],'little')==token for p in range(0x1800,0x1840,16))
        def cold():
            command(3);state,offset=snap();state[offset+0x1f76]=0;h.load(bytes(state))
        checks=0
        try:
            if a.consumer_title:h.run(480,[8]);h.run();h.run(1,[3]);h.run(3)
            else:h.run(100)
            for count in range(2,6):
                for mask in range(32):
                    cold()
                    if mask:play(blockers[mask],8,1)
                    notes.clear();writes.clear();play(groups[count],8,2)
                    assert owned(1)==[i for i in range(5) if mask&(1<<i)],(mask,count,owned(1))
                    free=[i for i in range(4,-1,-1) if not mask&(1<<i)]
                    expected=sorted(free[:count]) if len(free)>=count else []
                    assert owned(2)==expected,(mask,count,owned(2),expected,ram()[0x1720:0x1730].hex(),ram()[0x1800:0x1840].hex(),ram()[0x1f20:0x1f29].hex())
                    assert token_present(2)==bool(expected)
                    target=[(slot,0x2200+voice*32,(20+voice,30+voice,40+voice,50+voice),0xc0) for voice,slot in enumerate(expected)]
                    assert notes==target,(mask,count,notes,target)
                    command(6,2);assert not owned(2) and owned(1)==[i for i in range(5) if mask&(1<<i)]
                    assert not ram()[0x1d05];checks+=1
            # Refusal on a final protected resource cannot preempt earlier victims.
            cold();play(blockers[3],1,10);play(blockers[16],8,11);play(groups[5],2,12)
            assert owned(10)==[0,1] and owned(11)==[4] and not owned(12)
            # With four contexts occupied, claim one victim and the free FM5.
            cold()
            for i in range(4):play(blockers[1<<i],1,20+i)
            play(groups[2],2,30);assert owned(30)==[0,4] and not owned(20)
            for i in range(1,4):assert owned(20+i)==[i]
            # Free channels can still require a victim from the other chip.
            cold()
            for i,priority in enumerate((3,1,1,2)):play(blockers[1<<i],priority,70+i)
            play(noise_pair,1,74);assert not owned(74)
            assert all(owned(70+i)==[i] for i in range(4))
            play(noise_pair,4,75);assert owned(75)==[7,8] and not owned(71)
            assert all(owned(70+i)==[i] for i in (0,2,3))
            cold()
            for i in range(4):play(blockers[1<<i],2,70+i)
            play(tone_group,3,75);assert owned(75)==[6,7] and not owned(70)
            cold()
            for i in range(3):play(blockers[1<<i],1,70+i)
            play(psg_blockers[2],4,73);play(noise_pair,3,75)
            assert not owned(75) and owned(73)==[7]
            assert all(owned(70+i)==[i] for i in range(3))
            for effect,channels in ((single_fm,[4]),(groups[2],[3,4])):
                cold()
                for i,blocker in enumerate(psg_blockers):play(blocker,2,80+i)
                play(effect,3,84);assert owned(84)==channels and not owned(80)
                assert all(owned(80+i)==[5+i] for i in (1,2,3))
            # Preempting one group resource releases its whole instance.
            cold();play(groups[3],2,40);play(blockers[16],3,41)
            assert not owned(40) and owned(41)==[4]
            # Custom music-victim ranks, loop retention, pitch/off/end and stop-all.
            cold();state,offset=snap();state[offset+0x1f76]=31;state[offset+0x1f6b:offset+0x1f70]=bytes((0,3,1,4,2));h.load(bytes(state))
            play(groups[3],2,50);assert owned(50)==[0,2,4]
            writes.clear();h.run(80);assert not owned(50)
            assert all((slot,0x2201+voice*32) in writes for voice,slot in enumerate((0,2,4))),writes
            cold();play(blockers[31],1,60);h.run(270);assert owned(60)==list(range(5))
            command(3);assert not owned(60)
            cold();play(loop_group,2,61);h.run(150);assert owned(61)==[2,3,4]
            command(2);assert owned(61)==[2,3,4]
            command(6,61);assert not owned(61)
            r=ram();assert not r[0x1d05] and r[0x1738:0x1740]==bytes([165]*8) and r[0x1f78:0x1f80]==bytes([165]*8)
            print(json.dumps({'region':'pal' if a.pal else 'ntsc','occupancy_cases':checks,'exact_notes_levels_pan':True,'atomic_refusal':True,'full_context_preemption':True,'whole_group_release':True,'custom_ranks':True,'pitch_and_completion':True,'loops_and_stop':True,'fault':0,'guards':True}))
        finally:h.core.clp_chip_trace_set(type(cb)());h.close()
if __name__=='__main__':main()
