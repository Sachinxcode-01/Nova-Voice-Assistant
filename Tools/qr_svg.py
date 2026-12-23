"""Minimal zero-dependency ISO/IEC 18004 QR Code SVG generator (Byte mode, ECC L, V1-V6)."""

from __future__ import annotations

# (version, total_data_cw, ec_cw_per_block, num_blocks, alignment_centers)
_VERSIONS: tuple[tuple[int, int, int, int, tuple[int, ...]], ...] = (
    (1, 19, 7, 1, ()),
    (2, 34, 10, 1, (6, 18)),
    (3, 55, 15, 1, (6, 22)),
    (4, 80, 20, 1, (6, 26)),
    (5, 108, 26, 1, (6, 30)),
    (6, 136, 18, 2, (6, 34)),
)


def _gf_tables() -> tuple[list[int], list[int]]:
    exp = [0] * 512
    log = [0] * 256
    val = 1
    for i in range(255):
        exp[i] = val
        log[val] = i
        val <<= 1
        if val & 0x100:
            val ^= 0x11D
    for i in range(255, 512):
        exp[i] = exp[i - 255]
    return exp, log


_GF_EXP, _GF_LOG = _gf_tables()


def _gf_mul(a: int, b: int) -> int:
    return 0 if a == 0 or b == 0 else _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator(degree: int) -> list[int]:
    poly = [1]
    for i in range(degree):
        nxt = [0] * (len(poly) + 1)
        root = _GF_EXP[i]
        for j, coef in enumerate(poly):
            nxt[j] ^= coef
            nxt[j + 1] ^= _gf_mul(coef, root)
        poly = nxt
    return poly


def _rs_remainder(data: list[int], ec_len: int) -> list[int]:
    gen = _rs_generator(ec_len)
    rem = list(data) + [0] * ec_len
    for i in range(len(data)):
        factor = rem[i]
        if factor != 0:
            for j in range(1, len(gen)):
                rem[i + j] ^= _gf_mul(gen[j], factor)
    return rem[len(data) :]


def _choose_version(byte_len: int) -> tuple[int, int, int, int, tuple[int, ...]]:
    for spec in _VERSIONS:
        # 4-bit mode + 8-bit length + byte_len*8 + 4-bit terminator rounded up
        if byte_len + 2 <= spec[1]:
            return spec
    raise ValueError(f"QR payload too long ({byte_len} bytes; max 134).")


def _encode_codewords(payload: bytes, total_data: int, ec_len: int, num_blocks: int) -> list[int]:
    bits: list[int] = []

    def _push(val: int, width: int) -> None:
        for shift in range(width - 1, -1, -1):
            bits.append((val >> shift) & 1)

    _push(0b0100, 4)  # Byte mode
    _push(len(payload), 8)
    for b in payload:
        _push(b, 8)
    max_bits = total_data * 8
    _push(0, min(4, max_bits - len(bits)))
    while len(bits) % 8:
        bits.append(0)
    data = [int("".join(str(x) for x in bits[i : i + 8]), 2) for i in range(0, len(bits), 8)]
    pads = (0xEC, 0x11)
    idx = 0
    while len(data) < total_data:
        data.append(pads[idx % 2])
        idx += 1

    block_size = total_data // num_blocks
    data_blocks = [data[i * block_size : (i + 1) * block_size] for i in range(num_blocks)]
    ec_blocks = [_rs_remainder(blk, ec_len) for blk in data_blocks]

    interleaved: list[int] = []
    for i in range(block_size):
        for blk in data_blocks:
            interleaved.append(blk[i])
    for i in range(ec_len):
        for ec in ec_blocks:
            interleaved.append(ec[i])
    return interleaved


def _format_bits(mask: int) -> int:
    # ECC L = 0b01
    data = (0b01 << 3) | mask
    rem = data << 10
    for i in range(4, -1, -1):
        if rem & (1 << (i + 10)):
            rem ^= 0x537 << i
    return ((data << 10) | rem) ^ 0x5412


def _mask_bit(mask: int, r: int, c: int) -> bool:
    if mask == 0:
        return (r + c) % 2 == 0
    if mask == 1:
        return r % 2 == 0
    if mask == 2:
        return c % 3 == 0
    if mask == 3:
        return (r + c) % 3 == 0
    if mask == 4:
        return (r // 2 + c // 3) % 2 == 0
    if mask == 5:
        return ((r * c) % 2) + ((r * c) % 3) == 0
    if mask == 6:
        return (((r * c) % 2) + ((r * c) % 3)) % 2 == 0
    return (((r + c) % 2) + ((r * c) % 3)) % 2 == 0


def _build_base(size: int, alignments: tuple[int, ...]) -> tuple[list[list[int]], list[list[bool]]]:
    mat = [[0] * size for _ in range(size)]
    func = [[False] * size for _ in range(size)]

    def _set(r: int, c: int, val: int) -> None:
        if 0 <= r < size and 0 <= c < size:
            mat[r][c] = val
            func[r][c] = True

    def _finder(top: int, left: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                inside = 0 <= dr <= 6 and 0 <= dc <= 6
                dark = inside and (
                    dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4)
                )
                _set(top + dr, left + dc, 1 if dark else 0)

    _finder(0, 0)
    _finder(0, size - 7)
    _finder(size - 7, 0)

    for r in alignments:
        for c in alignments:
            if func[r][c]:
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    dark = max(abs(dr), abs(dc)) in (0, 2)
                    _set(r + dr, c + dc, 1 if dark else 0)

    for i in range(8, size - 8):
        val = 1 if i % 2 == 0 else 0
        if not func[6][i]:
            _set(6, i, val)
        if not func[i][6]:
            _set(i, 6, val)

    # Dark module + reserved format areas
    _set(size - 8, 8, 1)
    for i in range(9):
        if not func[8][i]:
            _set(8, i, 0)
        if not func[i][8]:
            _set(i, 8, 0)
    for i in range(8):
        if not func[8][size - 1 - i]:
            _set(8, size - 1 - i, 0)
        if not func[size - 1 - i][8]:
            _set(size - 1 - i, 8, 0)
    return mat, func


def _apply_format(mat: list[list[int]], size: int, mask: int) -> None:
    fmt = _format_bits(mask)
    for i in range(6):
        mat[8][i] = (fmt >> (14 - i)) & 1
    mat[8][7] = (fmt >> 8) & 1
    mat[8][8] = (fmt >> 7) & 1
    mat[7][8] = (fmt >> 6) & 1
    for i in range(6):
        mat[5 - i][8] = (fmt >> (5 - i)) & 1

    for i in range(7):
        mat[size - 1 - i][8] = (fmt >> (14 - i)) & 1
    for i in range(8):
        mat[8][size - 8 + i] = (fmt >> (7 - i)) & 1


def _penalty(mat: list[list[int]], size: int) -> int:
    score = 0
    for r in range(size):
        run = 1
        for c in range(1, size):
            if mat[r][c] == mat[r][c - 1]:
                run += 1
            else:
                if run >= 5:
                    score += run - 2
                run = 1
        if run >= 5:
            score += run - 2
    for c in range(size):
        run = 1
        for r in range(1, size):
            if mat[r][c] == mat[r - 1][c]:
                run += 1
            else:
                if run >= 5:
                    score += run - 2
                run = 1
        if run >= 5:
            score += run - 2
    for r in range(size - 1):
        for c in range(size - 1):
            s = mat[r][c] + mat[r][c + 1] + mat[r + 1][c] + mat[r + 1][c + 1]
            if s in (0, 4):
                score += 3
    p1, p2 = (1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0), (0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1)
    for r in range(size):
        row = tuple(mat[r])
        for c in range(size - 10):
            seg = row[c : c + 11]
            if seg == p1 or seg == p2:
                score += 40
    for c in range(size):
        col = tuple(mat[r][c] for r in range(size))
        for r in range(size - 10):
            seg = col[r : r + 11]
            if seg == p1 or seg == p2:
                score += 40
    dark = sum(sum(row) for row in mat)
    total = size * size
    score += abs((dark * 100) // total - 50) // 5 * 10
    return score


def qr_matrix(text: str) -> list[list[int]]:
    """Encode UTF-8 text (up to 134 bytes) into a QR code bit matrix."""
    payload = text.encode("utf-8")
    ver, total_data, ec_len, num_blocks, alignments = _choose_version(len(payload))
    size = 17 + 4 * ver
    codewords = _encode_codewords(payload, total_data, ec_len, num_blocks)
    bits = [(cw >> shift) & 1 for cw in codewords for shift in range(7, -1, -1)]
    base, func = _build_base(size, alignments)

    bit_idx = 0
    up = True
    col = size - 1
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if up else range(size)
        for r in rows:
            for c in (col, col - 1):
                if not func[r][c]:
                    base[r][c] = bits[bit_idx] if bit_idx < len(bits) else 0
                    bit_idx += 1
        up = not up
        col -= 2

    best_score = 10**9
    best_mat = base
    for mask in range(8):
        cand = [row[:] for row in base]
        for r in range(size):
            for c in range(size):
                if not func[r][c] and _mask_bit(mask, r, c):
                    cand[r][c] ^= 1
        _apply_format(cand, size, mask)
        sc = _penalty(cand, size)
        if sc < best_score:
            best_score = sc
            best_mat = cand
    return best_mat


def qr_svg(text: str, quiet: int = 4, module_px: int = 6) -> str:
    """Render UTF-8 text as a crisp self-contained QR SVG string."""
    mat = qr_matrix(text)
    size = len(mat)
    dim = (size + quiet * 2) * module_px
    rects = [
        f'<rect x="{(c + quiet) * module_px}" y="{(r + quiet) * module_px}" '
        f'width="{module_px}" height="{module_px}"/>'
        for r, row in enumerate(mat)
        for c, v in enumerate(row)
        if v
    ]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {dim} {dim}" '
        f'width="{dim}" height="{dim}" shape-rendering="crispEdges">'
        f'<rect width="{dim}" height="{dim}" fill="#fff"/>'
        f'<g fill="#000">{"".join(rects)}</g></svg>'
    )
