#!/usr/bin/env python3
"""Verify the Peasants physical controls, original input table and destination-only drawing."""
import argparse
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.patcher import hd_multires_complete_peasants as peasants


class PeasantsTests(unittest.TestCase):
    def test_selects_only_complete_hd_and_requires_original(self):
        self.assertNotEqual(peasants.stage(),peasants.primary.stage())
        with self.assertRaises(ValueError):
            peasants.stage("classic")
        with self.assertRaises(ValueError):
            peasants.build_candidate(b"unknown","1920x1080")

    def test_unique_facility_sites_and_bound_operands(self):
        sites = [*peasants.TEXT_CALLS,*peasants.RECT_CALLS,peasants.BADGE,peasants.ENTER,peasants.EXIT]
        self.assertEqual(len(sites),len(set(sites)))
        for resolution in peasants.RESOLUTIONS:
            w,h = map(int,resolution.split("x"))
            bundle = peasants._emit(0x600000,{"state_va":0x590000,"modal_entry_vas":{"is_active":0x570000}},w,h)
            self.assertEqual(len(peasants.clip.absolute_relocation_offsets(bundle)),97)
            self.assertEqual(len(peasants.ORIGINS),10)
            self.assertLess(len(bundle.code),4096)


def cpu_case(width,height,delta):
    import unicorn
    from unicorn import x86_const as x86
    test = unittest.TestCase()
    base, state, active = 0x600000,0x590000,0x570000
    owner = {"state_va":state,"modal_entry_vas":{"is_active":active}}
    routine = peasants._emit(base,owner,width,height)
    loaded = bytearray(routine.code)
    for offset in peasants.clip.absolute_relocation_offsets(routine):
        n,=struct.unpack_from("<I",loaded,offset)
        struct.pack_into("<I",loaded,offset,n+delta)
    machine = unicorn.Uc(unicorn.UC_ARCH_X86,unicorn.UC_MODE_32)
    machine.mem_map(0x400000+delta,0x220000)
    machine.mem_write(base+delta,bytes(loaded))
    machine.mem_write(active+delta,bytes.fromhex("b801000000c3"))
    stack,native = 0x615000+delta,0x6000100

    def put(address,value):
        machine.mem_write(address,struct.pack("<I",value))

    def get(address):
        return struct.unpack("<I",machine.mem_read(address,4))[0]

    put(state+delta+peasants.canvas.STATE["native"],native)
    put(0x511230+delta,peasants.canvas.PRIMARY+delta)
    put(peasants.TABLE+delta+10*53,0xffffffff)
    dx,dy=(width-640)//2,(height-480)//2
    slots=[(peasants.TABLE+delta+i*53+j*4,v,(dx,dy)[j]) for i,pair in enumerate(peasants.ORIGINS)
           for j,v in enumerate(pair)]
    for at,v,_ in slots:
        put(at,v)
    registers = [x86.UC_X86_REG_EAX,x86.UC_X86_REG_ECX,x86.UC_X86_REG_EDX,x86.UC_X86_REG_EBX,
                 x86.UC_X86_REG_EBP,x86.UC_X86_REG_ESI,x86.UC_X86_REG_EDI]

    def run(name,destination,*,eax=native,edx=0):
        inputs=[eax,11,edx,13,14,15,16]
        args=[266,343,90,2,0x4ef170+delta,42,37]
        machine.mem_write(stack,struct.pack("<8I",0x402000+delta,*args))
        machine.reg_write(x86.UC_X86_REG_ESP,stack)
        machine.reg_write(x86.UC_X86_REG_EFLAGS,0x246)
        for register,value in zip(registers,inputs):
            machine.reg_write(register,value)
        machine.emu_start(routine.entries[name]+delta,destination+delta,count=1024)
        test.assertEqual(machine.reg_read(x86.UC_X86_REG_EIP),destination+delta)
        test.assertEqual(machine.reg_read(x86.UC_X86_REG_ESP),stack)
        test.assertEqual(machine.reg_read(x86.UC_X86_REG_EFLAGS)&0x8d5,0x246&0x8d5)
        actual=[machine.reg_read(r) for r in registers]
        if name=="badge":
            inputs[1],inputs[3]=19+dy,383+dx
        test.assertEqual(actual,inputs)
        return list(struct.unpack("<7I",machine.mem_read(stack+4,28)))

    # A bad final descriptor must prevent all coordinate writes.
    last=slots[-1]
    put(last[0],last[1]+1)
    run("enter",0x40BAE0)
    test.assertTrue(all(get(at)==v for at,v,_ in slots[:-1]))
    put(last[0],last[1])
    run("enter",0x40BAE0)
    test.assertTrue(all(get(at)==v+offset for at,v,offset in slots))
    run("enter",0x40BAE0)
    test.assertTrue(all(get(at)==v+offset for at,v,offset in slots))
    test.assertEqual(run("quantity",0x40C150),[266+dx,343+dx,90+dy,2,0x4ef170+delta,42,37])
    test.assertEqual(run("restore",0x4024E0),[266,343,90+dx,2+dy,0x4ef170+delta,42,37])
    test.assertEqual(run("restore",0x4024E0,eax=native+8),[266,343,90,2,0x4ef170+delta,42,37])
    run("badge",peasants.BADGE+10)
    run("leave",0x436AF0)
    test.assertTrue(all(get(at)==v for at,v,_ in slots))
    test.assertEqual(run("quantity",0x40C150),[266,343,90,2,0x4ef170+delta,42,37])
    put(state+delta+peasants.canvas.STATE["fault"],1)
    run("enter",0x40BAE0)
    test.assertTrue(all(get(at)==v for at,v,_ in slots))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cpu",action="store_true",help="execute the actual emitted x86 with Unicorn")
    args=parser.parse_args()
    if not unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(PeasantsTests)).wasSuccessful():
        raise SystemExit(1)
    if args.cpu:
        for resolution in peasants.RESOLUTIONS:
            w,h=map(int,resolution.split("x"))
            for delta in (0,0x30000):
                cpu_case(w,h,delta)
            print(resolution,"preferred and rebased coordinates passed",flush=True)
