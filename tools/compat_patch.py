"""Modern-Windows compatibility patches for River.exe (no translation).

Usage: python -I tools/compat_patch.py <original River.exe> <output River.exe>

Patches (see docs/DESIGN.md):
  nt        skip the "does not run on Windows NT" refusal
  cdcheck   skip the CD-audio track-length check
  music     MCI cdaudio -> waveaudio playing Music\\02.wav..05.wav (relative to the working directory)
  help      WinHelpA -> open <exe dir>\\River.HTM in the default browser; HELP_QUIT is a no-op
  enquete   survey save dialog no longer defaults to a removable drive (A:\\)
  reloc     relocations under replaced code cleared; new ones added for the caves; the image is marked
            IMAGE_FILE_RELOCS_STRIPPED so it always loads at 0x400000 (the translation's moved strings and caves
            carry no relocations, so a forced rebase under system-wide Mandatory ASLR would break it)
  cpuid     the MMX check called `cpuid; ret` written to the stack (crashes when DEP covers all programs):
            cpuid is now inline
  cwd       at start-up the working directory is set to the exe's folder (music and pictures use relative paths)
Every patch asserts the original bytes first, so a different build of the exe is refused.
"""
import hashlib
import struct
import sys

import pefile

ORIGINAL_SHA256 = "f48df894"  # prefix check only; the installer verifies the full hash
BASE = 0x400000


class Image:
    def __init__(self, data: bytes):
        self.b = bytearray(data)
        self.pe = pefile.PE(data=data, fast_load=True)
        self.pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])

    def off(self, va: int) -> int:
        return self.pe.get_offset_from_rva(va - BASE)

    def patch(self, va: int, old: bytes, new: bytes):
        o = self.off(va)
        cur = bytes(self.b[o:o + len(old)])
        if cur != old:
            raise SystemExit(f"unexpected bytes at {va:#x}: {cur.hex()} (expected {old.hex()})")
        if len(new) > len(old):
            raise SystemExit(f"patch at {va:#x} longer than original")
        self.b[o:o + len(new)] = new

    def put(self, va: int, data: bytes):
        """Write into section slack (must currently be zero)."""
        o = self.off(va)
        if any(self.b[o:o + len(data)]):
            raise SystemExit(f"slack at {va:#x} is not empty")
        self.b[o:o + len(data)] = data

    def iat(self, dll: str, name: str) -> int:
        for e in self.pe.DIRECTORY_ENTRY_IMPORT:
            if e.dll.decode().lower() == dll.lower():
                for i in e.imports:
                    if i.name and i.name.decode() == name:
                        return i.address
        raise SystemExit(f"import {dll}!{name} not found")

    def section(self, name: str):
        return next(s for s in self.pe.sections if s.Name.rstrip(b"\0").decode() == name)


def rel32(src_next: int, dst: int) -> bytes:
    return struct.pack("<i", dst - src_next)


def build(data: bytes) -> bytes:
    im = Image(data)
    new_relocs = []  # VAs of absolute operands we add

    # --- slack layout -------------------------------------------------------
    text, rdata = im.section(".text"), im.section(".rdata")
    text_end = BASE + text.VirtualAddress + text.Misc_VirtualSize
    rdata_end = BASE + rdata.VirtualAddress + rdata.Misc_VirtualSize
    cave = (text_end + 0xF) & ~0xF
    strs = (rdata_end + 0xF) & ~0xF

    s_wave = strs
    s_names = strs + 0x10                      # 4 x 16-byte entries
    s_shell = s_names + 0x40
    s_sea = s_shell + 0x10
    s_url = s_sea + 0x10
    s_open = s_url + 0x10
    strings = (b"waveaudio".ljust(16, b"\0")
               + b"".join(f"Music\\{n:02d}.wav".encode().ljust(16, b"\0") for n in range(2, 6))
               + b"SHELL32.dll".ljust(16, b"\0") + b"ShellExecuteA".ljust(16, b"\0")
               + b"file:///".ljust(16, b"\0") + b"open".ljust(16, b"\0"))
    im.put(strs, strings)

    # --- nt / cdcheck / enquete ------------------------------------------------
    im.patch(0x4117A9, b"\x74\x26", b"\xEB\x26")
    im.patch(0x43A772, b"\x74\x37", b"\xEB\x37")
    im.patch(0x41C8B9, bytes.fromhex("0f84ab000000"), b"\x90" * 6)
    # cpuid: `call [ebp-0xC]` (a stack buffer holding 0F A2 C3) -> inline cpuid; both sites lie inside pushad/popad
    for site in (0x413964, 0x41396C):
        im.patch(site, b"\xFF\x55\xF4", b"\x0F\xA2\x90")
    im.patch(0x4C2F5C, b"A:\\\x00", b"\x00\x00\x00\x00")

    # --- music: cave_open -------------------------------------------------------
    # Called in place of `mov [esp+0xC], "cdaudio"` inside the MCI open function (0x4462D0).
    # In the cave: lpstrDeviceType = [esp+0x10], lpstrElementName = [esp+0x14], track arg = [esp+0x3C].
    c_open = cave
    code = bytearray()
    code += b"\xC7\x44\x24\x10" + struct.pack("<I", s_wave); new_relocs.append(c_open + 4)
    code += b"\x8B\x54\x24\x3C"          # mov edx,[esp+0x3c]
    code += b"\x85\xD2\x75\x02\xB2\x02"  # test edx,edx; jnz +2; mov dl,2 (track 0 = availability probe)
    code += b"\xC1\xE2\x04"              # shl edx,4
    code += b"\x81\xC2" + struct.pack("<I", s_names - 0x20); new_relocs.append(c_open + len(code) - 4)
    code += b"\x89\x54\x24\x14\xC3"      # mov [esp+0x14],edx; ret
    im.put(c_open, bytes(code))
    im.patch(0x4462D8, bytes.fromhex("c744240c582b4e00"), b"\xE8" + rel32(0x4462DD, c_open) + b"\x90\x90\x90")
    im.patch(0x4462E9, b"\x68\x02\x20\x00\x00", b"\x68\x02\x22\x00\x00")  # open flags 0x2002 -> 0x2202 (+ELEMENT)
    flag_sites = [  # (va, old, new) single immediates from R2 table
        (0x446398, 0x0A, 0x00),  # time format TMSF -> ms
        (0x4463D3, 0x10, 0x00), (0x4464B7, 0x10, 0x00), (0x44676D, 0x10, 0x00),  # STATUS LENGTH w/o MCI_TRACK
        (0x446534, 0x0D, 0x05), (0x446653, 0x0D, 0x05),  # PLAY NOTIFY|FROM (no TO)
        (0x4467E7, 0x09, 0x01),  # resume: PLAY NOTIFY
    ]
    for va, old, new in flag_sites:
        im.patch(va, bytes([old]), bytes([new]))

    # --- help: cave_help (stdcall hwnd, file, cmd, data) ---------------------
    # Opens "file:///" + help path. A URL, not a bare path: on Windows 11 a bare .htm path can raise
    # "Pick an application" when the UserChoiceLatest association is unset (VERIFIED on Windows 11, 2026-12-06).
    c_help = (c_open + len(code) + 0xF) & ~0xF
    gmh, gpa = im.iat("KERNEL32.dll", "GetModuleHandleA"), im.iat("KERNEL32.dll", "GetProcAddress")
    lcpy, lcat = im.iat("KERNEL32.dll", "lstrcpyA"), im.iat("KERNEL32.dll", "lstrcatA")
    BUF = 0x210
    h = bytearray()

    def absref(prefix: bytes, value: int):
        nonlocal h
        h += prefix + struct.pack("<I", value)
        new_relocs.append(c_help + len(h) - 4)

    h += b"\x83\x7C\x24\x0C\x02"                   # cmp dword [esp+0xC], HELP_QUIT
    h += b"\x74\x00"; j1 = len(h) - 1              # je done
    h += b"\x81\xEC" + struct.pack("<I", BUF)      # sub esp, BUF   (buffer at [esp])
    absref(b"\x68", s_url)                         # push "file:///"
    h += b"\x8D\x44\x24\x04\x50"                   # lea eax,[esp+4]; push eax
    absref(b"\xFF\x15", lcpy)                      # lstrcpyA(buf, "file:///")
    h += b"\xFF\xB4\x24" + struct.pack("<I", BUF + 8)  # push [esp+BUF+8] (file)
    h += b"\x8D\x44\x24\x04\x50"                   # lea eax,[esp+4]; push eax
    absref(b"\xFF\x15", lcat)                      # lstrcatA(buf, file)
    absref(b"\x68", s_shell)
    absref(b"\xFF\x15", gmh)                       # GetModuleHandleA("SHELL32.dll")
    absref(b"\x68", s_sea)
    h += b"\x50"
    absref(b"\xFF\x15", gpa)                       # GetProcAddress(.., "ShellExecuteA")
    h += b"\x85\xC0\x74\x00"; j2 = len(h) - 1      # test eax,eax; je cleanup
    h += b"\x89\xE2"                               # mov edx, esp (buf)
    h += b"\x6A\x01\x6A\x00\x6A\x00\x52"           # SW_SHOWNORMAL, dir, params, file=buf
    absref(b"\x68", s_open)                        # verb "open"
    h += b"\xFF\xB4\x24" + struct.pack("<I", BUF + 4 + 20)  # push hwnd
    h += b"\xFF\xD0"                               # call eax (ShellExecuteA)
    cleanup = len(h)
    h += b"\x81\xC4" + struct.pack("<I", BUF)      # add esp, BUF
    done = len(h)
    h += b"\xB8\x01\x00\x00\x00\xC2\x10\x00"       # return TRUE; ret 0x10
    h[j1] = done - (j1 + 1)
    h[j2] = cleanup - (j2 + 1)
    im.put(c_help, bytes(h))
    for site in (0x482ABF, 0x496075):
        im.patch(site, bytes.fromhex("ff15684c4f00"), b"\xE8" + rel32(site + 5, c_help) + b"\x90")
    im.patch(0x4B2318, b".HLP", b".HTM")

    # --- cwd: cave_cwd, called in place of `call 0x4138F0` (CPU check) early in InitInstance -------------
    # GetModuleFileNameA(NULL, buf, 260); cut at the last '\'; SetCurrentDirectoryA(buf); jmp 0x4138F0.
    # eax/ecx/edx are free here (the caller reloads ecx right after); a failure just leaves the directory as is.
    c_cwd = (c_help + len(h) + 0xF) & ~0xF
    gmf, scd = im.iat("KERNEL32.dll", "GetModuleFileNameA"), im.iat("KERNEL32.dll", "SetCurrentDirectoryA")
    w = bytearray()
    w += b"\x81\xEC" + struct.pack("<I", 0x108)          # sub esp, 0x108
    w += b"\x68" + struct.pack("<I", 0x104)              # push 260
    w += b"\x8D\x44\x24\x04\x50"                         # lea eax,[esp+4]; push eax
    w += b"\x6A\x00"                                     # push 0
    w += b"\xFF\x15" + struct.pack("<I", gmf); new_relocs.append(c_cwd + len(w) - 4)
    w += b"\x8D\x14\x04"                                 # lea edx,[esp+eax]
    loop = len(w)
    w += b"\x39\xE2\x76\x00"; jdone = len(w) - 1         # cmp edx,esp; jbe done
    w += b"\x4A\x80\x3A\x5C\x75\x00"; jl = len(w) - 1    # dec edx; cmp byte [edx],'\'; jne loop
    w[jl] = (loop - (jl + 1)) & 0xFF
    w += b"\xC6\x02\x00\x54"                             # mov byte [edx],0; push esp
    w += b"\xFF\x15" + struct.pack("<I", scd); new_relocs.append(c_cwd + len(w) - 4)
    w[jdone] = len(w) - (jdone + 1)
    w += b"\x81\xC4" + struct.pack("<I", 0x108)          # add esp, 0x108
    w += b"\xE9" + rel32(c_cwd + len(w) + 5, 0x4138F0)   # jmp 0x4138F0
    im.put(c_cwd, bytes(w))
    im.patch(0x4117D3, b"\xE8" + rel32(0x4117D8, 0x4138F0), b"\xE8" + rel32(0x4117D8, c_cwd))

    # --- section sizes ---------------------------------------------------------
    cave_end = c_cwd + len(w)
    str_end = strs + len(strings)
    for sec, end in ((text, cave_end), (rdata, str_end)):
        need = end - BASE - sec.VirtualAddress
        if need > sec.SizeOfRawData:
            raise SystemExit(f"{sec.Name} slack exhausted")
        o = sec.get_file_offset() + 8
        struct.pack_into("<I", im.b, o, max(sec.Misc_VirtualSize, need))

    # --- relocations ---------------------------------------------------------------
    fix_relocs(im, kill=[0x4462DC, 0x482AC1, 0x496077], add=new_relocs)
    ch = im.pe.FILE_HEADER.get_file_offset() + 18
    struct.pack_into("<H", im.b, ch, struct.unpack_from("<H", im.b, ch)[0] | 0x0001)  # IMAGE_FILE_RELOCS_STRIPPED
    return bytes(im.b)


def fix_relocs(im: Image, kill, add):
    dd = im.pe.OPTIONAL_HEADER.DATA_DIRECTORY[5]
    start, size = dd.VirtualAddress, dd.Size
    o0 = im.pe.get_offset_from_rva(start)
    p, killed = 0, set()
    while p < size:
        page, bsz = struct.unpack_from("<II", im.b, o0 + p)
        for i in range((bsz - 8) // 2):
            eo = o0 + p + 8 + 2 * i
            e = struct.unpack_from("<H", im.b, eo)[0]
            va = BASE + page + (e & 0xFFF)
            if e >> 12 == 3 and va in kill:
                struct.pack_into("<H", im.b, eo, 0)  # IMAGE_REL_BASED_ABSOLUTE (padding)
                killed.add(va)
        p += bsz
    if killed != set(kill):
        raise SystemExit(f"reloc entries not found: {set(kill) - killed}")
    # append one block per page
    blocks = b""
    for page in sorted({(va - BASE) & ~0xFFF for va in add}):
        ents = [0x3000 | ((va - BASE) & 0xFFF) for va in add if (va - BASE) & ~0xFFF == page]
        if len(ents) % 2:
            ents.append(0)
        blocks += struct.pack("<II", page, 8 + 2 * len(ents)) + struct.pack(f"<{len(ents)}H", *ents)
    sec = next(s for s in im.pe.sections if s.contains_rva(start))
    if start + size + len(blocks) - sec.VirtualAddress > sec.SizeOfRawData:
        raise SystemExit(".reloc slack exhausted")
    im.put(BASE + start + size, blocks)
    dd_off = im.pe.OPTIONAL_HEADER.get_file_offset() + 96 + 5 * 8 + 4
    struct.pack_into("<I", im.b, dd_off, size + len(blocks))
    vs = start + size + len(blocks) - sec.VirtualAddress
    struct.pack_into("<I", im.b, sec.get_file_offset() + 8, max(sec.Misc_VirtualSize, vs))


def main(src: str, dst: str) -> int:
    data = open(src, "rb").read()
    if not hashlib.sha256(data).hexdigest().startswith(ORIGINAL_SHA256):
        raise SystemExit("not the known River.exe build")
    out = build(data)
    open(dst, "wb").write(out)
    print("patched", dst, hashlib.sha256(out).hexdigest())
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
