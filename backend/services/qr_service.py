"""Pure-Python QR Code SVG generator (ISO/IEC 18004 Byte Mode, ECC-L, Version 1-6) for DishCheck tables."""
from __future__ import annotations

import secrets
from xml.sax.saxutils import escape

# GF(256) tables for Reed-Solomon (primitive poly 0x11D)
_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]

# Version specs for ECC Level L: (version, total_data_cw, ec_cw_per_block, alignment_centers)
_VERSIONS_L = [
    (1, 19, 7, []),
    (2, 34, 10, [6, 18]),
    (3, 55, 15, [6, 22]),
    (4, 80, 20, [6, 26]),
    (5, 108, 26, [6, 30]),
    (6, 136, 18, [6, 34]),  # note: v6 has 2 blocks of 68; keep v1-v5 single-block for simplicity
]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _EXP[_LOG[a] + _LOG[b]]


def _rs_gen_poly(deg: int) -> list[int]:
    g = [1]
    for i in range(deg):
        ng = [0] * (len(g) + 1)
        a = _EXP[i]
        for j, gv in enumerate(g):
            ng[j] ^= gv
            ng[j + 1] ^= _gf_mul(gv, a)
        g = ng
    return g


def _rs_remainder(data: list[int], ec_len: int) -> list[int]:
    gen = _rs_gen_poly(ec_len)
    res = list(data) + [0] * ec_len
    for i in range(len(data)):
        coef = res[i]
        if coef != 0:
            for j in range(len(gen)):
                res[i + j] ^= _gf_mul(gen[j], coef)
    return res[len(data):]


def _encode_qr_matrix(text: str) -> list[list[bool]]:
    raw = text.encode("utf-8")
    # Pick smallest version 1..5 (single block ECC-L, capacity up to 106 bytes)
    ver, data_cw, ec_cw, align = next(
        (v for v in _VERSIONS_L[:5] if len(raw) + 2 <= v[1]),
        _VERSIONS_L[4],
    )
    if len(raw) + 2 > data_cw:
        raw = raw[: data_cw - 2]

    bits: list[int] = []

    def push(val: int, length: int) -> None:
        for b in range(length - 1, -1, -1):
            bits.append((val >> b) & 1)

    push(0b0100, 4)  # Byte mode
    push(len(raw), 8)
    for byte in raw:
        push(byte, 8)
    # Terminator + byte pad
    push(0, min(4, data_cw * 8 - len(bits)))
    while len(bits) % 8 != 0:
        bits.append(0)
    pad_bytes = [0xEC, 0x11]
    idx = 0
    while len(bits) < data_cw * 8:
        push(pad_bytes[idx % 2], 8)
        idx += 1

    codewords = [sum(bits[i + b] << (7 - b) for b in range(8)) for i in range(0, len(bits), 8)]
    ec = _rs_remainder(codewords, ec_cw)
    all_cw = codewords + ec
    stream: list[int] = []
    for cw in all_cw:
        for b in range(7, -1, -1):
            stream.append((cw >> b) & 1)

    size = ver * 4 + 17
    mat: list[list[bool | None]] = [[None] * size for _ in range(size)]
    func: list[list[bool]] = [[False] * size for _ in range(size)]

    def set_fn(r: int, c: int, val: bool) -> None:
        if 0 <= r < size and 0 <= c < size:
            mat[r][c] = val
            func[r][c] = True

    def place_finder(r0: int, c0: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = r0 + dr, c0 + dc
                if not (0 <= r < size and 0 <= c < size):
                    continue
                in_outer = 0 <= dr <= 6 and 0 <= dc <= 6
                val = False
                if in_outer:
                    val = dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4)
                set_fn(r, c, val)

    place_finder(0, 0)
    place_finder(0, size - 7)
    place_finder(size - 7, 0)

    # Alignment patterns
    for ar in align:
        for ac in align:
            if (ar < 9 and ac < 9) or (ar < 9 and ac > size - 10) or (ar > size - 10 and ac < 9):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    set_fn(ar + dr, ac + dc, max(abs(dr), abs(dc)) != 1)

    # Timing patterns + dark module
    for i in range(8, size - 8):
        set_fn(6, i, i % 2 == 0)
        set_fn(i, 6, i % 2 == 0)
    set_fn(size - 8, 8, True)

    # Reserve format info areas
    for i in range(9):
        if not func[8][i]:
            set_fn(8, i, False)
        if not func[i][8]:
            set_fn(i, 8, False)
    for i in range(8):
        if not func[8][size - 1 - i]:
            set_fn(8, size - 1 - i, False)
        if not func[size - 1 - i][8]:
            set_fn(size - 1 - i, 8, False)

    # Place data bits (zigzag) + mask 0 ((r + c) % 2 == 0)
    bit_idx = 0
    up = True
    col = size - 1
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if up else range(size)
        for r in rows:
            for dc in (0, -1):
                c = col + dc
                if not func[r][c]:
                    b = stream[bit_idx] if bit_idx < len(stream) else 0
                    bit_idx += 1
                    masked = b ^ (1 if (r + c) % 2 == 0 else 0)
                    mat[r][c] = bool(masked)
        col -= 2
        up = not up

    # Format info for ECC-L (01) + Mask 0 (000) -> 01000 -> BCH+mask = 0x77C4 (15 bits: 111011111000100)
    fmt = 0x77C4
    for i in range(6):
        v = bool((fmt >> (14 - i)) & 1)
        mat[8][i] = v
        mat[size - 1 - i][8] = v
    mat[8][7] = bool((fmt >> 8) & 1)
    mat[size - 7][8] = bool((fmt >> 8) & 1)
    mat[8][8] = bool((fmt >> 7) & 1)
    mat[7][8] = bool((fmt >> 6) & 1)
    for i in range(6):
        v = bool((fmt >> (5 - i)) & 1)
        mat[5 - i][8] = v
        mat[8][size - 6 + i] = v

    return [[bool(cell) for cell in row] for row in mat]


def generate_qr_svg(url: str, label: str = "") -> str:
    """Return a clean, printable SVG containing the scannable QR code and optional table label."""
    mat = _encode_qr_matrix(url)
    n = len(mat)
    scale = 6
    quiet = 4
    dim = (n + quiet * 2) * scale
    label_h = 28 if label else 0
    rects = []
    for r in range(n):
        for c in range(n):
            if mat[r][c]:
                x = (c + quiet) * scale
                y = (r + quiet) * scale
                rects.append(f'<rect x="{x}" y="{y}" width="{scale}" height="{scale}" fill="#17100C"/>')
    label_svg = (
        f'<text x="{dim // 2}" y="{dim + 16}" text-anchor="middle" '
        f'font-family="monospace" font-size="13" font-weight="700" fill="#17100C">{escape(label)}</text>'
        if label
        else ""
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {dim} {dim + label_h}" '
        f'width="{dim}" height="{dim + label_h}" shape-rendering="crispEdges">'
        f'<rect width="{dim}" height="{dim + label_h}" fill="#FFFFFF"/>'
        f'{"".join(rects)}{label_svg}</svg>'
    )


def new_qr_token() -> str:
    return secrets.token_urlsafe(24)
