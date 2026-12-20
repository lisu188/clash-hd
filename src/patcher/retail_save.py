"""Checked retail-only save fixes. Emit 32-bit Watcom/Win32 code, no game data."""
import struct

from .battle_hd_complete_startup_slots import ORIGIN


def _word(n):
    return struct.pack('<I', n)


class _Block:
    """Resolve local labels and original-image near transfers after emitting."""
    def __init__(self, base):
        self.base = base
        self.buf = bytearray()
        self.labels = {}
        self.refs = []
        self.relocations = []

    def emit(self, code, *words):
        self.buf.extend(bytes.fromhex(code))
        for n in words:
            self.buf.extend(_word(n))

    def address(self, code, target):
        self.emit(code)
        self.relocations.append(self.base + len(self.buf))
        self.emit("", target)

    def mark(self, label):
        if label in self.labels:
            raise ValueError(label)
        self.labels[label] = self.base + len(self.buf)

    def branch(self, opcode, target):
        self.emit(opcode)
        self.refs.append((len(self.buf), target))
        self.emit('00 00 00 00')

    def jump(self, target):
        self.branch('e9', target)

    def call(self, target):
        self.branch('e8', target)

    def failed(self, target):
        self.emit('85 c0')
        self.branch('0f 84', target)

    def nonzero(self, target):
        self.emit('85 c0')
        self.branch('0f 85', target)

    def text(self, value):
        # Push a pointer to a trailing C string without an image relocation.
        data = value.encode('ascii') + b'\0'
        self.emit('e8', len(data))
        self.buf.extend(data)

    def notify(self, message):
        # MB_TASKMODAL | MB_ICONERROR, no owner, CRT register convention.
        self.emit('60 68', 0x2010)
        self.text('Clash')
        self.text(message)
        self.address('6a 00 ff 15', 0x4ea418)  # MessageBoxA
        self.emit('61')

    def done(self):
        for pos, ref in self.refs:
            dest = self.labels[ref] if isinstance(ref, str) else ref
            struct.pack_into('<i', self.buf, pos, dest - self.base - pos - 4)
        return bytes(self.buf), self.relocations


OPEN, CLOSE, READ, WRITE = 0x475cc8, 0x475dc3, 0x4764b5, 0x475f8a
SEEK, FORMAT = 0x47ba86, 0x4761ce
CREATE_DIR, DELETE, ATTRS = 0x4ea478, 0x4ea490, 0x4ea500
LAST_ERROR, MOVE, REMOVE_DIR = 0x4ea50c, 0x4ea564, 0x4ea588
LOAD_ERROR = 'Cannot load this slot. Check the matching DAT and FAC files in the save folder.'


def _rows(base, top, miss, resume):
    b = _Block(base)
    b.emit('81 ea', top)  # y relative to the painted first row
    b.emit('81 fa', 9*22+20)
    b.branch('0f 87', miss)  # unsigned, so negative offsets are outside
    # Each painted rectangle has 21 pixels on a 22-pixel pitch. The
    # separator at remainder 21 should never confirm the preceding slot.
    b.emit('50 89 d0')  # preserve EAX, copy offset
    b.mark('subtract')
    b.emit('83 e8 16')
    b.branch('0f 83', 'subtract')
    b.emit('83 f8 ff 58')  # remainder 21 minus 22, POP preserves flags
    b.branch('0f 84', miss)
    b.jump(resume)
    return b.done()


def _selection_changed(base, redraw, resume):
    # The native double-click tolerance can straddle two different rows.
    # A click which changes the selection must only repaint that selection.
    b = _Block(base)
    b.call(redraw)
    b.jump(resume)
    return b.done()


def _delete(base, resume, consume):
    b = _Block(base)
    b.address('8b 3d', 0x543d24)  # edi = cursor
    b.address('80 bf', 0x543d28)
    b.emit('00')                # the current byte, before cursor+1
    b.branch('0f 84', consume)  # still clear the Delete key
    b.jump(resume)
    return b.done()


def _stream_close(b):
    # Watcom records a failed stream operation in FILE.flags & 0x20.
    # Preserve it before fclose releases FILE, then include flush/close errors.
    b.emit('52 0f b6 50 0c 83 e2 20 52')
    b.call(CLOSE)
    b.emit('5a 09 d0 5a')


def _fac_write_close(base):
    b = _Block(base)
    _stream_close(b)
    # The traversal is over. Reuse its dead module local across cleanup calls.
    b.emit('89 44 24 14')
    b.jump(0x47b59e)
    return b.done()


def _fac_write_result(base):
    b = _Block(base)
    b.emit('31 c0 83 7c 24 14 00 0f 94 c0')
    b.jump(0x47b5ca)
    return b.done()


def _fac_read_close(base):
    b = _Block(base)
    _stream_close(b)
    b.nonzero(0x47b8f6)
    b.jump(0x47b8ed)  # retain the engine's parser error check
    return b.done()


def _save_pair(base):
    """Stage both files, then replace with no-clobber moves and rollback.

    CreateDirectoryA exclusively owns one scratch directory per slot. Never
    reuse an existing directory, which may contain a previous recovery copy.
    This is not a crash-atomic transaction across two filesystem entries.
    """
    b = _Block(base)
    # Original save prologue saved all nonvolatile registers. EDI holds slot,
    # EBP holds title. ESI addresses the following bounded stack strings.
    dat, fac, folder, ndat, nfac, odat, ofac = 0, 16, 32, 48, 72, 96, 120
    b.emit('81 ec', 144)
    b.emit('89 e6')
    for offset, fmt in [(dat, r'save\%d.dat'), (fac, r'save\%d.fac'),
                        (folder, r'save\%d.tmp'), (ndat, r'save\%d.tmp\new.dat'),
                        (nfac, r'save\%d.tmp\new.fac'), (odat, r'save\%d.tmp\old.dat'),
                        (ofac, r'save\%d.tmp\old.fac')]:
        b.emit('57')
        b.text(fmt)
        b.emit(f'8d 46 {offset:02x} 50')
        b.call(FORMAT)
        b.emit('83 c4 0c')

    def push_name(off):
        b.emit(f'8d 46 {off:02x} 50')

    def api(fn, *names):
        for offset in reversed(names):
            push_name(offset)
        b.address('ff 15', fn)

    # Refuse read-only targets, directories and reparse points. Allow an
    # absent target only when Win32 positively reports FILE_NOT_FOUND.
    for off in (dat, fac):
        api(ATTRS, off)
        b.emit('83 f8 ff')
        b.branch('0f 85', 'exists'+str(off))
        b.address('ff 15', LAST_ERROR)
        b.emit('83 f8 02')
        b.branch('0f 85', 'fail')
        b.jump('allowed'+str(off))
        b.mark('exists'+str(off))
        b.emit('a9', 0x411)
        b.branch('0f 85', 'fail')
        b.mark('allowed'+str(off))

    b.emit('6a 00')
    api(CREATE_DIR, folder)
    b.failed('fail')
    b.address(f'8d 46 {ndat:02x} ba', 0x4f94af)  # wb
    b.call(OPEN)
    b.failed('discard')
    b.emit('89 c7')  # EDI = DAT stream
    for size in [16, 586398]:
        if size == 16:
            b.emit('89 e8')
        else:
            b.address('a1', 0x5202e4)
        b.emit('89 f9 bb', 1)
        b.emit('ba', size)
        b.call(WRITE)
        b.emit('83 f8 01')
        b.branch('0f 85', 'close_failed_write')
    b.emit('89 f8')
    _stream_close(b)
    b.nonzero('discard')
    b.emit(f'8d 46 {nfac:02x} 31 db ba', 2)
    b.call(0x47b4c0)  # game facts serializer
    b.failed('discard')

    # Bit 0/1 of EDI identify backups actually created by this invocation.
    b.emit('31 ff')
    for bit, old, backup in [(1, dat, odat), (2, fac, ofac)]:
        api(MOVE, old, backup)
        b.emit('85 c0')
        b.branch('0f 85', 'backed'+str(bit))
        b.address('ff 15', LAST_ERROR)
        b.emit('83 f8 02')
        b.branch('0f 85', 'rollback')
        b.jump('next'+str(bit))
        b.mark('backed'+str(bit))
        b.emit(f'83 cf {bit:02x}')
        b.mark('next'+str(bit))
    api(MOVE, ndat, dat)
    b.failed('rollback')
    api(MOVE, nfac, fac)
    b.failed('undo_dat')
    for bit, backup in [(1, odat), (2, ofac)]:
        b.emit('f7 c7', bit)
        b.branch('0f 84', 'skip'+str(bit))
        api(DELETE, backup)
        b.mark('skip'+str(bit))
    api(REMOVE_DIR, folder)
    b.nonzero('saved')
    b.notify('Game saved. Keep the remaining .tmp folder until you have checked the new save.')
    b.mark('saved')
    b.emit('b8', 1)
    b.jump('exit')

    b.mark('undo_dat')
    # Never delete the installed DAT on a failed second move. Park it
    # back inside our directory, leaving prior copies recoverable on error.
    api(MOVE, dat, ndat)
    b.mark('rollback')
    for bit, old, backup in [(1, dat, odat), (2, fac, ofac)]:
        b.emit('f7 c7', bit)
        b.branch('0f 84', 'restored'+str(bit))
        api(MOVE, backup, old)
        b.mark('restored'+str(bit))
    b.jump('discard')
    b.mark('close_failed_write')
    b.emit('89 f8')
    b.call(CLOSE)
    b.mark('discard')
    api(DELETE, ndat)
    api(DELETE, nfac)
    api(REMOVE_DIR, folder)  # fails if either prior file remains, by design
    b.mark('fail')
    b.emit('31 c0')
    b.mark('exit')
    b.emit('81 c4', 144)
    b.jump(0x444484)
    return b.done()


def _confirm(base):
    b = _Block(base)
    b.call(0x4443e0)
    b.nonzero(0x4449a4)
    b.notify('Save failed. Check free space and permissions. If a slot .tmp folder exists, preserve its files before retrying.')
    b.jump(0x444981)  # no done flag on failure
    return b.done()


def _preflight(base):
    # Both load dialogs call here before tearing down the current screen.
    b = _Block(base)
    b.emit('53 51 52 56 57 83 ec 64 89 c7 83 f8 09')
    b.branch('0f 87', 'fail')
    b.emit('89 e2')
    b.call(0x4443c0)
    b.address('89 e0 ba', 0x4f94bf)
    b.call(OPEN)
    b.failed('fail')  # empty slot
    b.emit('89 c6 31 db ba', 586413)
    b.call(SEEK)
    b.nonzero('close_error')
    b.emit('89 e0 89 f1 ba', 1)
    b.emit('bb', 1)
    b.call(READ)
    b.emit('83 f8 01')
    b.branch('0f 85', 'close_error')
    b.emit('89 f0')
    b.call(CLOSE)
    b.nonzero('error')
    b.emit('89 f8 89 e2')
    b.call(0x4443d0)
    b.address('89 e0 ba', 0x502860)
    b.call(OPEN)
    b.failed('error')
    b.call(CLOSE)
    b.nonzero('error')
    b.emit('b8', 1)
    b.jump('return')
    b.mark('close_error')
    b.emit('89 f0')
    b.call(CLOSE)
    b.mark('error')
    b.notify(LOAD_ERROR)
    b.mark('fail')
    b.emit('31 c0')
    b.mark('return')
    b.emit('83 c4 64 5f 5e 5a 59 5b c3')
    return b.done()


def _load_body(base):
    b = _Block(base)
    b.call(SEEK)
    b.nonzero('close_error')
    b.emit('89 f1 bb', 1)
    b.emit('ba', 586398)
    b.address('a1', 0x5202e4)
    b.call(READ)
    b.emit('83 f8 01')
    b.branch('0f 85', 'close_error')
    b.emit('89 f0')
    _stream_close(b)
    b.nonzero('fail')
    b.jump(0x4444e9)
    b.mark('close_error')
    b.emit('89 f0')
    b.call(CLOSE)
    b.mark('fail')
    b.emit('5b 31 c0')  # undo EBX saved only on the open-success path
    b.jump(0x4444b3)
    return b.done()


def _load_facts(base):
    b = _Block(base)
    b.call(0x47b890)
    b.failed(0x444697)  # EAX=0, return via original epilogue
    b.jump(0x444683)
    return b.done()


def _play_if_loaded(base, resume):
    b = _Block(base)
    b.failed('error')
    b.call(0x40b660)
    b.jump(resume)
    b.mark('error')
    # These four callers initialized the game resources before loading.
    # Normally PlayGame releases them on exit. Balance that work ourselves
    # on this branch and clear the palette pointer left by native teardown.
    b.emit('60')
    b.call(0x40b020)
    b.address('c7 05', 0x5202f4)
    b.emit('', 0)
    b.emit('61')
    b.notify(LOAD_ERROR)
    b.jump(resume)
    return b.done()


def build(p):
    def hook(va, original, builder, note):
        def assemble(base):
            code, relocations = builder(base)
            for operand in relocations:
                p.relocate(operand)
            return code
        p.hook(va, original, assemble, note)

    # Complete HD centers the active dialogs; the two secondary routines
    # retain native coordinates, including their X bounds.
    dy = ORIGIN[1]
    for va, top, miss in [(0x444f9c, 137+dy, 0x445036), (0x444a0f, 137, 0x444aa0),
                          (0x448a97, 155+dy, 0x448aee), (0x44a40e, 155, 0x44a45e)]:
        old = '81 ea ' + _word(top + (5 if va in (0x444f9c, 0x444a0f) else 0)).hex()
        hook(va, old, lambda base, y=top, m=miss, v=va: _rows(base, y, m, v+6),
               'Align slot selection with painted rows and reject clicks outside the list')
    for va, old, redraw, resume in [
        (0x44501c, 'e8 5f f7 ff ff', 0x444780, 0x445036),
        (0x444a8d, 'e8 ee fc ff ff', 0x444780, 0x444aa0),
        (0x448ad4, 'e8 67 16 00 00', 0x44a140, 0x448aee),
        (0x44a444, 'e8 f7 fc ff ff', 0x44a140, 0x44a45e),
    ]:
        hook(va, old, lambda base, r=redraw, end=resume: _selection_changed(base, r, end),
             'Only confirm a double-click on the same slot')
    for va, consume in [(0x445165, 0x4451a8), (0x444b5c, 0x444b9f)]:
        hook(va, '8b 3d 24 3d 54 00',
               lambda base, v=va, c=consume: _delete(base, v+6, c),
               'Ignore Delete on the title terminator while consuming the key')
    for va, old, builder, note in [
        (0x47b599, 'e8 25 a8 ff ff', _fac_write_close, 'Retain facts stream errors across serializer cleanup'),
        (0x47b5c5, 'b8 01 00 00 00', _fac_write_result, 'Report failed facts writes and close'),
        (0x47b8e8, 'e8 d6 a4 ff ff', _fac_read_close, 'Reject facts stream and close errors'),
        (0x44442f, 'ba af 94 4f 00', _save_pair, 'Stage both files and restore backups on failed replacement'),
        (0x44499f, 'e8 3c fa ff ff', _confirm, 'Keep Save open and report failure'),
        (0x444750, '52 83 ec 64 89 e2', _preflight, 'Check DAT length and FAC availability before leaving the game'),
        (0x4444c7, 'e8 ba 75 03 00', _load_body, 'Require DAT seek, full read and close before restoring state'),
        (0x44467e, 'e8 0d 72 03 00', _load_facts, 'Reject failed facts loads before refreshing the map'),
    ]:
        hook(va, old, builder, note)
    for va, old in [(0x40bac5, 'e8 96 fb ff ff'), (0x448b74, 'e8 e7 2a fc ff'),
                    (0x44a4ff, 'e8 5c 11 fc ff'), (0x40155f, 'e8 fc a0 00 00')]:
        hook(va, old, lambda base, v=va: _play_if_loaded(base, v+5),
               'Report load failure and skip gameplay on incomplete state')
