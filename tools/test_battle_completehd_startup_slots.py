"""Verify the startup Load row placement and source/destination separation."""
import json
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_startup_slots as slots

try:
    import unicorn as uc
    from unicorn import x86_const as x86
except ImportError:
    uc = None


class StartupSlots(unittest.TestCase):
    def test_sites_are_disjoint_and_predecessor_bytes_checked(self):
        edits = sorted(slots.coordinate_edits())
        self.assertEqual(len(edits), 10)
        end=0
        for va,old,new,name in edits:
            self.assertGreaterEqual(va,end)
            self.assertNotEqual(old,new,name)
            self.assertEqual(len(old),len(new))
            end=va+len(old)
        self.assertEqual(end,0x643798)
        self.assertRaises(ValueError,slots.build_candidate,b"unknown","1920x1080")

    @unittest.skipUnless(uc, "optional Unicorn unavailable")
    def test_machine_adapters_keep_native_copy_source_and_move_physical_cursor(self):
        code,copy=slots._code()
        def replay(entry,target,regs,stack,delta):
            machine=uc.Uc(uc.UC_ARCH_X86,uc.UC_MODE_32)
            for page in {slots.PADDING+delta & ~4095,target+delta & ~4095,0xa00000}:
                machine.mem_map(page,4096)
            machine.mem_write(slots.PADDING+delta,code)
            sp=0xa00200
            machine.reg_write(x86.UC_X86_REG_ESP,sp)
            for reg,value in regs.items():machine.reg_write(reg,value)
            flags=0x246
            machine.reg_write(x86.UC_X86_REG_EFLAGS,flags)
            machine.mem_write(sp,struct.pack("<"+"I"*len(stack),*stack))
            machine.emu_start(entry+delta,target+delta,count=20)
            self.assertEqual(machine.reg_read(x86.UC_X86_REG_EIP),target+delta)
            self.assertEqual(machine.reg_read(x86.UC_X86_REG_EFLAGS),flags)
            self.assertEqual(machine.reg_read(x86.UC_X86_REG_ESP),sp)
            return ([machine.reg_read(reg) for reg in regs],
                    list(struct.unpack("<"+"I"*len(stack),machine.mem_read(sp,4*len(stack)))))
        for delta in (0,0x300000):
            for row in range(10):
                top=155+row*22
                regs={x86.UC_X86_REG_EAX:0x544cd8+delta,x86.UC_X86_REG_EDX:244,
                      x86.UC_X86_REG_ECX:420,x86.UC_X86_REG_EBX:top}
                self.assertEqual(replay(slots.PADDING,slots.CURSOR,regs,[0x1234,top+20],delta),
                                ([0x544cd8+delta,884,1060,top+300],[0x1234,top+320]))
                regs={x86.UC_X86_REG_EAX:0xaaa000,x86.UC_X86_REG_EDX:0,x86.UC_X86_REG_ECX:top,x86.UC_X86_REG_EBX:244}
                self.assertEqual(replay(copy,slots.RESTORE,regs,[0x1234,420,top+20,244,top],delta),
                                 (list(regs.values()),[0x1234,420,top+20,884,top+300]))

    @unittest.skipUnless(uc,"optional Unicorn unavailable")
    def test_machine_hit_arithmetic_each_row_and_old_location(self):
        sites={va:new for va,old,new,purpose in slots.coordinate_edits()}
        addr=0x100000
        # Replay the original unsigned-range equivalent branch structure using
        # the issued immediates/division and native 22-pixel spacing.
        code=(sites[0x448A7D]+bytes.fromhex("7c20")+sites[0x448A88]+bytes.fromhex("7f19")+
              sites[0x448A97]+bytes.fromhex("b91600000089d0")+sites[0x448AA4]+
              bytes.fromhex("83f8097703eb06")+bytes.fromhex("b8ffffffff90"))
        # Use the known end/jump labels rather than hand-count offsets.
        code=bytearray(code)
        fail=code.index(bytes.fromhex("b8ffffffff"))
        end=len(code)
        for jump,target in ((5,fail),(12,fail),(code.index(bytes.fromhex("7703")),fail),(code.index(bytes.fromhex("eb06")),end)):
            code[jump+1]=target-jump-2
        machine=uc.Uc(uc.UC_ARCH_X86,uc.UC_MODE_32)
        machine.mem_map(addr,4096);machine.mem_write(addr,bytes(code))
        def selected(x,y):
            machine.reg_write(x86.UC_X86_REG_EAX,x)
            machine.reg_write(x86.UC_X86_REG_EDX,y)
            machine.emu_start(addr,addr+len(code),count=25)
            return machine.reg_read(x86.UC_X86_REG_EAX)
        for row in range(10):
            for x in (884,960,1050):
                for offset in (0,10,21):
                    self.assertEqual(selected(x,455+22*row+offset),row)
            self.assertEqual(selected(320,166+22*row),0xffffffff)
        for x,y in ((883,465),(1051,465),(960,454),(960,675)):
            self.assertEqual(selected(x,y),0xffffffff)


if __name__=="__main__":
    unittest.main()
