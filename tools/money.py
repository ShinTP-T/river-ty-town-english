"""English money formatter for River.exe (replaces the Japanese one in place).

Original (0x4487d0, stdcall, ret 0xC): format(value_in_10k_yen, char *buf, BOOL add_yen) writes
"%4d<cho>%04d<oku>%04d<man>" style Japanese units and appends "<en>" when add_yen != 0 (VERIFIED by disassembly).

Replacement writes the exact amount in yen with thousands separators: value 299998765 -> "2,999,987,650,000",
plus " yen" when add_yen. Same width in pixels as the Japanese form ("2999oku8765man-en" = 12 full-width chars).
The routine fits inside the original function body (226 bytes), so no new executable code section is needed.
"""
import struct

FUNC_VA = 0x4487D0
FUNC_END = 0x4488B2  # first byte after the original "ret 0xc"


def _code():
    # (bytes or (kind, label)) items; kind 'r8' / 'r32' = relative jump target
    L = []

    def b(h):
        L.append(bytes.fromhex(h))

    def lab(n):
        L.append(("label", n))

    def j8(op, n):
        L.append(bytes.fromhex(op))
        L.append(("r8", n))

    def call(n):
        L.append(b"\xE8")
        L.append(("r32", n))

    b("53 56 57 55")            # push ebx, esi, edi, ebp
    b("8B 44 24 14")            # mov eax, [esp+0x14]   value
    b("8B 7C 24 18")            # mov edi, [esp+0x18]   buf
    b("83 EC 20")               # sub esp, 0x20         reversed digit buffer
    b("8B F4")                  # mov esi, esp
    b("85 C0")                  # test eax, eax
    j8("7D", "pos")             # jge pos
    b("F7 D8")                  # neg eax
    b("C6 07 2D")               # mov byte [edi], '-'
    b("47")                     # inc edi
    lab("pos")
    b("BB 0A 00 00 00")         # mov ebx, 10
    b("33 C9")                  # xor ecx, ecx          digits since last comma
    b("85 C0")                  # test eax, eax
    j8("75", "nz")              # jnz nz
    b("C6 06 30")               # mov byte [esi], '0'
    b("46")                     # inc esi
    j8("EB", "rev")             # jmp rev
    lab("nz")
    b("B2 30")                  # mov dl, '0'
    b("BD 04 00 00 00")         # mov ebp, 4            value is in units of 10,000 yen
    lab("zl")
    call("emit")
    b("4D")                     # dec ebp
    j8("75", "zl")              # jnz zl
    lab("dl")
    b("33 D2")                  # xor edx, edx
    b("F7 F3")                  # div ebx
    b("80 C2 30")               # add dl, '0'
    call("emit")
    b("85 C0")                  # test eax, eax
    j8("75", "dl")              # jnz dl
    lab("rev")
    b("3B F4")                  # cmp esi, esp
    j8("76", "rdone")           # jbe rdone
    b("4E")                     # dec esi
    b("8A 06")                  # mov al, [esi]
    b("88 07")                  # mov [edi], al
    b("47")                     # inc edi
    j8("EB", "rev")             # jmp rev
    lab("rdone")
    b("83 7C 24 3C 00")         # cmp dword [esp+0x3c], 0   add_yen
    j8("74", "nflag")           # je nflag
    b("C7 07 20 79 65 6E")      # mov dword [edi], ' yen'
    b("83 C7 04")               # add edi, 4
    lab("nflag")
    b("C6 07 00")               # mov byte [edi], 0
    b("83 C4 20")               # add esp, 0x20
    b("5D 5F 5E 5B")            # pop ebp, edi, esi, ebx
    b("C2 0C 00")               # ret 0xC
    lab("emit")                 # dl = character; inserts ',' every 3 digits
    b("83 F9 03")               # cmp ecx, 3
    j8("75", "e1")              # jne e1
    b("C6 06 2C")               # mov byte [esi], ','
    b("46")                     # inc esi
    b("33 C9")                  # xor ecx, ecx
    lab("e1")
    b("88 16")                  # mov [esi], dl
    b("46")                     # inc esi
    b("41")                     # inc ecx
    b("C3")                     # ret
    return L


def assemble(base=FUNC_VA, items=None, limit=None) -> bytes:
    items = _code() if items is None else items
    labels, pos = {}, 0
    for it in items:
        if isinstance(it, bytes):
            pos += len(it)
        elif it[0] == "label":
            labels[it[1]] = pos
        else:
            pos += 1 if it[0] == "r8" else 4  # r32, abs32call, diff32
    out = bytearray()
    for it in items:
        if isinstance(it, bytes):
            out += it
        elif it[0] == "r8":
            d = labels[it[1]] - (len(out) + 1)
            assert -128 <= d <= 127
            out += struct.pack("<b", d)
        elif it[0] == "r32":
            out += struct.pack("<i", labels[it[1]] - (len(out) + 4))
        elif it[0] == "diff32":  # imm32 = label difference (position-independent data access)
            out += struct.pack("<i", labels[it[1]] - labels[it[2]])
        elif it[0] == "abs32call":  # call to a fixed VA
            out += struct.pack("<i", it[1] - (base + len(out) + 4))
    assert len(out) <= (limit or FUNC_END - FUNC_VA), len(out)
    return bytes(out)


# ---------------------------------------------------------------------------------------------------------------
# Second formatter (0x448460, stdcall, ret 0x14): CString *f(CString *ret, __int64 value, LPCSTR suffix, int groups)
# Original: value split into 10^4 groups with Japanese unit words (cho/oku/man); `groups` (0 = 4) limits how many
# groups are shown from 10^12 down, i.e. the low 4*(4-groups) digits are dropped; suffix appended (yen/days/cases).
# Replacement: exact value with thousands separators, dropped digits printed as zeros, then the suffix.
BIG_VA = 0x448460
BIG_END = 0x448747       # epilogue ends at 0x448746; SEH unwind funclets after it become unused
CSTRING_FROM_LPCSTR = 0x485747  # CString::CString(LPCSTR), thiscall, ret 4 (VERIFIED: static initialisers)


def _big_code():
    L = []

    def b(h):
        L.append(bytes.fromhex(h))

    def lab(n):
        L.append(("label", n))

    def j8(op, n):
        L.append(bytes.fromhex(op))
        L.append(("r8", n))

    def call(n):
        L.append(b"\xE8")
        L.append(("r32", n))

    b("55 8B EC")               # push ebp; mov ebp, esp
    b("81 EC 80 00 00 00")      # sub esp, 0x80   rev digits [ebp-0x80], output [ebp-0x60]
    b("53 56 57")               # push ebx, esi, edi
    b("8D 7D A0")               # lea edi, [ebp-0x60]
    b("8B 45 0C")               # mov eax, [ebp+0xC]   lo
    b("8B 55 10")               # mov edx, [ebp+0x10]  hi
    b("85 D2")                  # test edx, edx
    j8("7D", "pos")             # jge pos
    b("F7 D8")                  # neg eax
    b("83 D2 00")               # adc edx, 0
    b("F7 DA")                  # neg edx
    b("C6 07 2D")               # mov byte [edi], '-'
    b("47")                     # inc edi
    lab("pos")
    b("89 45 0C")               # mov [ebp+0xC], eax
    b("89 55 10")               # mov [ebp+0x10], edx
    b("BB 0A 00 00 00")         # mov ebx, 10
    # unit by size (eax:edx = |value|): a "million" field shows >= 1 billion in billions ("300.0 billion", not
    # "300,000.00 million", which overflowed the Info window); a "billion" field shows < 1 billion in millions
    # ("200.00 million", not "0.2 billion")
    b("8B 4D 18")               # mov ecx, [ebp+0x18]  groups
    b("83 F9 03")               # cmp ecx, 3
    j8("75", "a2")              # jne a2
    b("85 D2")                  # test edx, edx
    j8("75", "set2")            # jnz set2
    b("3D 00 CA 9A 3B")         # cmp eax, 1e9
    j8("72", "adone")           # jb adone
    lab("set2")
    b("C7 45 18 02 00 00 00")   # mov dword [ebp+0x18], 2
    j8("EB", "adone")           # jmp adone
    lab("a2")
    b("83 F9 02")               # cmp ecx, 2
    j8("75", "adone")           # jne adone
    b("85 D2")                  # test edx, edx
    j8("75", "adone")           # jnz adone
    b("3D 00 CA 9A 3B")         # cmp eax, 1e9
    j8("73", "adone")           # jae adone
    b("C7 45 18 03 00 00 00")   # mov dword [ebp+0x18], 3
    lab("adone")
    b("8B 4D 18")               # mov ecx, [ebp+0x18]  groups
    b("85 C9")                  # test ecx, ecx
    j8("74", "g4")              # jz g4
    b("83 F9 04")               # cmp ecx, 4
    j8("76", "gok")             # jbe gok
    lab("g4")
    b("B9 04 00 00 00")         # mov ecx, 4
    lab("gok")
    b("89 4D 18")               # mov [ebp+0x18], ecx  normalised groups g (1..4)
    b("F7 D9")                  # neg ecx
    b("83 C1 04")               # add ecx, 4
    b("C1 E1 02")               # shl ecx, 2           k = 4*(4-g) digits below the shown precision
    lab("tl")
    b("85 C9")                  # test ecx, ecx
    j8("74", "tdone")           # jz tdone
    b("51")                     # push ecx
    call("d10")
    b("59")                     # pop ecx
    b("49")                     # dec ecx
    j8("EB", "tl")              # jmp tl
    lab("tdone")
    b("8D 75 80")               # lea esi, [ebp-0x80]
    b("33 C9")                  # xor ecx, ecx
    b("8B 45 0C")               # mov eax, [ebp+0xC]
    b("0B 45 10")               # or eax, [ebp+0x10]
    j8("75", "nz")              # jnz nz
    b("C7 45 18 04 00 00 00")   # mov dword [ebp+0x18], 4   zero: plain "0", no scale word
    b("B2 30")                  # mov dl, '0'
    call("emit")
    j8("EB", "rev")             # jmp rev
    lab("nz")
    b("8B 45 18")               # mov eax, [ebp+0x18]
    b("48")                     # dec eax              d = g-1 decimals (trillion 0, billion 1, million 2)
    # 4 significant digits, like billions ("300.0 billion"): millions >= 100 get 1 decimal ("448.5 million", not
    # "448.50 million"), so the widest amount fits a Budget Window column (96 px; VERIFIED 2026-12-07 on screen)
    b("83 F8 02")               # cmp eax, 2
    j8("75", "dok")             # jne dok
    b("83 7D 10 00")            # cmp dword [ebp+0x10], 0
    j8("75", "dcut")            # jne dcut
    b("81 7D 0C 10 27 00 00")   # cmp dword [ebp+0xC], 10000   (value now in units of 10,000 yen)
    j8("72", "dok")             # jb dok
    lab("dcut")
    call("d10")
    b("B8 01 00 00 00")         # mov eax, 1
    lab("dok")
    b("83 F8 03")               # cmp eax, 3
    j8("74", "dl")              # je dl                g=4: exact, no decimals
    b("85 C0")                  # test eax, eax
    j8("74", "dl")              # jz dl
    lab("fl")
    b("50")                     # push eax
    call("d10")
    b("58")                     # pop eax
    b("80 C2 30")               # add dl, '0'
    b("88 16")                  # mov [esi], dl
    b("46")                     # inc esi
    b("48")                     # dec eax
    j8("75", "fl")              # jnz fl
    b("C6 06 2E")               # mov byte [esi], '.'
    b("46")                     # inc esi
    lab("dl")                   # integer part with thousands separators (at least one digit)
    call("d10")
    b("80 C2 30")               # add dl, '0'
    call("emit")
    b("8B 45 0C")               # mov eax, [ebp+0xC]
    b("0B 45 10")               # or eax, [ebp+0x10]
    j8("75", "dl")              # jnz dl
    lab("rev")
    b("8D 45 80")               # lea eax, [ebp-0x80]
    lab("rl")
    b("3B F0")                  # cmp esi, eax
    j8("76", "rdone")           # jbe rdone
    b("4E")                     # dec esi
    b("8A 16")                  # mov dl, [esi]
    b("88 17")                  # mov [edi], dl
    b("47")                     # inc edi
    j8("EB", "rl")              # jmp rl
    lab("rdone")
    b("8D 4D FC")               # lea ecx, [ebp-4]     output limit
    b("8B 55 18")               # mov edx, [ebp+0x18]
    b("83 FA 04")               # cmp edx, 4
    j8("74", "nscale")          # je nscale
    call("getpc")               # eax = address of "pc"
    lab("pc")
    L.append(bytes.fromhex("05"))                                  # add eax, imm32
    L.append(("diff32", "words", "pc"))
    b("4A")                     # dec edx
    b("8D 14 92")               # lea edx, [edx+edx*4]
    b("03 D2")                  # add edx, edx         (g-1)*10
    b("03 C2")                  # add eax, edx
    call("cpy")
    lab("nscale")
    b("8B 45 14")               # mov eax, [ebp+0x14]  suffix
    b("85 C0")                  # test eax, eax
    j8("74", "nsuf")            # jz nsuf
    # singular: output is exactly "1" -> " days"/" cases" lose the final 's' ("1 day", not "1 days")
    b("8D 55 A1")               # lea edx, [ebp-0x5F]
    b("3B FA")                  # cmp edi, edx
    j8("75", "plural")          # jne plural
    b("80 7D A0 31")            # cmp byte [ebp-0x60], '1'
    j8("75", "plural")          # jne plural
    call("cpy")
    b("80 7F FF 73")            # cmp byte [edi-1], 's'
    j8("75", "nsuf")            # jne nsuf
    b("4F")                     # dec edi
    j8("EB", "nsuf")            # jmp nsuf
    lab("plural")
    call("cpy")
    lab("nsuf")
    b("C6 07 00")               # mov byte [edi], 0
    b("8D 45 A0")               # lea eax, [ebp-0x60]
    b("50")                     # push eax
    b("8B 4D 08")               # mov ecx, [ebp+8]
    L.append(b"\xE8")
    L.append(("abs32call", CSTRING_FROM_LPCSTR))
    b("8B 45 08")               # mov eax, [ebp+8]
    b("5F 5E 5B")               # pop edi, esi, ebx
    b("8B E5 5D")               # mov esp, ebp; pop ebp
    b("C2 14 00")               # ret 0x14
    lab("getpc")
    b("8B 04 24")               # mov eax, [esp]
    b("C3")                     # ret
    lab("cpy")                  # copy NUL-terminated [eax] to [edi], stop at ecx
    b("3B F9")                  # cmp edi, ecx
    j8("73", "cpyx")            # jae cpyx
    b("8A 10")                  # mov dl, [eax]
    b("84 D2")                  # test dl, dl
    j8("74", "cpyx")            # jz cpyx
    b("88 17")                  # mov [edi], dl
    b("47")                     # inc edi
    b("40")                     # inc eax
    j8("EB", "cpy")             # jmp cpy
    lab("cpyx")
    b("C3")                     # ret
    lab("d10")                  # value /= 10 (unsigned 64-bit in [ebp+0xC]); edx = remainder
    b("8B 45 10")               # mov eax, [ebp+0x10]
    b("33 D2")                  # xor edx, edx
    b("F7 F3")                  # div ebx
    b("89 45 10")               # mov [ebp+0x10], eax
    b("8B 45 0C")               # mov eax, [ebp+0xC]
    b("F7 F3")                  # div ebx
    b("89 45 0C")               # mov [ebp+0xC], eax
    b("C3")                     # ret
    lab("emit")
    b("83 F9 03")               # cmp ecx, 3
    j8("75", "e1")              # jne e1
    b("C6 06 2C")               # mov byte [esi], ','
    b("46")                     # inc esi
    b("33 C9")                  # xor ecx, ecx
    lab("e1")
    b("88 16")                  # mov [esi], dl
    b("46")                     # inc esi
    b("41")                     # inc ecx
    b("C3")                     # ret
    lab("words")                # 10-byte slots, indexed by g-1
    for w in (" trillion", " billion", " million"):
        L.append(w.encode().ljust(10, b"\0"))
    return L


SCALE = {1: (0, " trillion"), 2: (1, " billion"), 3: (2, " million")}


def big_reference(value, suffix, groups):
    g = groups if 1 <= groups <= 4 else 4
    if g == 3 and abs(value) >= 10 ** 9:
        g = 2
    elif g == 2 and abs(value) < 10 ** 9:
        g = 3
    k = 4 * (4 - g)
    n = abs(value) // 10 ** k
    sign = "-" if value < 0 else ""
    if n == 0:
        return sign + "0" + suffix
    if g == 4:
        if n == 1 and not sign and suffix.endswith("s"):
            suffix = suffix[:-1]  # "1 day", "1 response"
        return sign + f"{n:,}" + suffix
    d, word = SCALE[g]
    if g == 3 and n >= 10 ** 4:  # 4 significant digits: "448.5 million"
        d, n = 1, n // 10
    s = f"{n // 10 ** d:,}" + (f".{n % 10 ** d:0{d}d}" if d else "")
    return sign + s + word + suffix


def assemble_big() -> bytes:
    return assemble(BIG_VA, _big_code(), BIG_END - BIG_VA)


def big_emulate(value, suffix, groups):
    from unicorn import Uc, UC_ARCH_X86, UC_MODE_32
    from unicorn.x86_const import UC_X86_REG_ESP
    mu = Uc(UC_ARCH_X86, UC_MODE_32)
    mu.mem_map(0x400000, 0x100000)
    mu.mem_map(0x100000, 0x10000)
    mu.mem_write(BIG_VA, assemble_big())
    # stub CString(LPCSTR): copy the pointer into *this, ret 4
    mu.mem_write(CSTRING_FROM_LPCSTR, bytes.fromhex("8B442404 8901 8BC1 C20400"))
    stop, ret, sfx, esp = 0x401000, 0x108000, 0x108100, 0x10F000
    mu.mem_write(sfx, suffix.encode() + b"\0")
    lo, hi = value & 0xFFFFFFFF, (value >> 32) & 0xFFFFFFFF
    mu.mem_write(esp, struct.pack("<IIIIII", stop, ret, lo, hi, sfx, groups & 0xFFFFFFFF))
    mu.reg_write(UC_X86_REG_ESP, esp)
    mu.emu_start(BIG_VA, stop)
    assert mu.reg_read(UC_X86_REG_ESP) == esp + 24, "stack not balanced"
    ptr = struct.unpack("<I", mu.mem_read(ret, 4))[0]
    raw = bytes(mu.mem_read(ptr, 96))
    return raw[:raw.index(0)].decode("ascii")


def reference(value: int, add_yen: bool) -> str:
    s = f"{value * 10000:,}" if value else "0"
    return s + (" yen" if add_yen else "")


def emulate(value: int, add_yen: bool) -> str:
    """Run the routine in Unicorn and return the string it writes (test helper)."""
    from unicorn import Uc, UC_ARCH_X86, UC_MODE_32
    from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EAX
    code = assemble()
    mu = Uc(UC_ARCH_X86, UC_MODE_32)
    mu.mem_map(0x400000, 0x100000)
    mu.mem_map(0x100000, 0x10000)
    mu.mem_write(FUNC_VA, code)
    stop, buf, esp = 0x401000, 0x108000, 0x10F000
    mu.mem_write(buf, b"\xCC" * 64)
    mu.mem_write(esp, struct.pack("<IiII", stop, value, buf, 1 if add_yen else 0))
    mu.reg_write(UC_X86_REG_ESP, esp)
    mu.reg_write(UC_X86_REG_EAX, 0x12345678)
    mu.emu_start(FUNC_VA, stop)
    assert mu.reg_read(UC_X86_REG_ESP) == esp + 16, "stack not balanced"
    raw = bytes(mu.mem_read(buf, 64))
    return raw[:raw.index(0)].decode("ascii")


if __name__ == "__main__":
    import random
    vals = [0, 1, 9, 10, 99, 100, 999, 1000, 9999, 10000, 12345, 99999999, 100000000, 299998765,
            2147483647, -1, -12345, -2147483647] + [random.randint(-10**9, 2 * 10**9) for _ in range(300)]
    n = 0
    for v in vals:
        for f in (False, True):
            got, want = emulate(v, f), ("-" + reference(-v, f) if v < 0 else reference(v, f))
            assert got == want, (v, f, got, want)
            n += 1
    print(f"{len(assemble())} bytes; {n} emulated cases match")
    n = 0
    bvals = [0, 1, 2, 9999, 10000, 12345678, 300000000000, 299987650000, 10 ** 16 + 7, 2 ** 63 - 1, -5, -10 ** 13]
    bvals += [random.randint(-10 ** 15, 10 ** 17) for _ in range(200)]
    for v in bvals:
        for sfx in ("", " yen", " days", " responses", "s"):
            for g in (0, 1, 2, 3, 4):
                got, want = big_emulate(v, sfx, g), big_reference(v, sfx, g)
                assert got == want, (v, sfx, g, got, want)
                n += 1
    print(f"{len(assemble_big())} bytes; {n} emulated cases match (big)")
