import typing

import atcoder._bit
import atcoder._math
from atcoder.modint import ModContext, Modint


_sum_e = {}  # _sum_e[i] = ies[0] * ... * ies[i - 1] * es[i]


def _butterfly(a: typing.List[Modint]) -> None:
    g = atcoder._math._primitive_root(a[0].mod())
    n = len(a)
    h = atcoder._bit._ceil_pow2(n)

    if a[0].mod() not in _sum_e:
        es = [Modint(0)] * 30  # es[i]^(2^(2+i)) == 1
        ies = [Modint(0)] * 30
        cnt2 = atcoder._bit._bsf(a[0].mod() - 1)
        e = Modint(g) ** ((a[0].mod() - 1) >> cnt2)
        ie = e.inv()
        for i in range(cnt2, 1, -1):
            # e^(2^i) == 1
            es[i - 2] = e
            ies[i - 2] = ie
            e = e * e
            ie = ie * ie
        sum_e = [Modint(0)] * 30
        now = Modint(1)
        for i in range(cnt2 - 1):
            sum_e[i] = es[i] * now
            now *= ies[i]
        _sum_e[a[0].mod()] = sum_e
    else:
        sum_e = _sum_e[a[0].mod()]

    for ph in range(1, h + 1):
        w = 1 << (ph - 1)
        p = 1 << (h - ph)
        now = Modint(1)
        for s in range(w):
            offset = s << (h - ph + 1)
            for i in range(p):
                left = a[i + offset]
                right = a[i + offset + p] * now
                a[i + offset] = left + right
                a[i + offset + p] = left - right
            now *= sum_e[atcoder._bit._bsf(~s)]


_sum_ie = {}  # _sum_ie[i] = es[0] * ... * es[i - 1] * ies[i]


def _butterfly_inv(a: typing.List[Modint]) -> None:
    g = atcoder._math._primitive_root(a[0].mod())
    n = len(a)
    h = atcoder._bit._ceil_pow2(n)

    if a[0].mod() not in _sum_ie:
        es = [Modint(0)] * 30  # es[i]^(2^(2+i)) == 1
        ies = [Modint(0)] * 30
        cnt2 = atcoder._bit._bsf(a[0].mod() - 1)
        e = Modint(g) ** ((a[0].mod() - 1) >> cnt2)
        ie = e.inv()
        for i in range(cnt2, 1, -1):
            # e^(2^i) == 1
            es[i - 2] = e
            ies[i - 2] = ie
            e = e * e
            ie = ie * ie
        sum_ie = [Modint(0)] * 30
        now = Modint(1)
        for i in range(cnt2 - 1):
            sum_ie[i] = ies[i] * now
            now *= es[i]
        _sum_ie[a[0].mod()] = sum_ie
    else:
        sum_ie = _sum_ie[a[0].mod()]

    for ph in range(h, 0, -1):
        w = 1 << (ph - 1)
        p = 1 << (h - ph)
        inow = Modint(1)
        for s in range(w):
            offset = s << (h - ph + 1)
            for i in range(p):
                left = a[i + offset]
                right = a[i + offset + p]
                a[i + offset] = left + right
                a[i + offset + p] = Modint(
                    (a[0].mod() + left.val() - right.val()) * inow.val())
            inow *= sum_ie[atcoder._bit._bsf(~s)]


def convolution_mod(a: typing.List[Modint],
                    b: typing.List[Modint]) -> typing.List[Modint]:
    n = len(a)
    m = len(b)

    if n == 0 or m == 0:
        return []

    if min(n, m) <= 60:
        if n < m:
            n, m = m, n
            a, b = b, a
        ans = [Modint(0) for _ in range(n + m - 1)]
        for i in range(n):
            for j in range(m):
                ans[i + j] += a[i] * b[j]
        return ans

    z = 1 << atcoder._bit._ceil_pow2(n + m - 1)

    while len(a) < z:
        a.append(Modint(0))
    _butterfly(a)

    while len(b) < z:
        b.append(Modint(0))
    _butterfly(b)

    for i in range(z):
        a[i] *= b[i]
    _butterfly_inv(a)
    a = a[:n + m - 1]

    iz = Modint(z).inv()
    for i in range(n + m - 1):
        a[i] *= iz

    return a


_fft_info: typing.Dict[int, typing.List[typing.List[int]]] = {}


def _info(mod: int) -> typing.List[typing.List[int]]:
    # Root tables of the C++ AtCoder Library's fft_info for this modulus.
    if mod in _fft_info:
        return _fft_info[mod]
    g = atcoder._math._primitive_root(mod)
    rank2 = atcoder._bit._bsf(mod - 1)
    root = [0] * (rank2 + 1)
    iroot = [0] * (rank2 + 1)
    root[rank2] = pow(g, (mod - 1) >> rank2, mod)
    iroot[rank2] = pow(root[rank2], mod - 2, mod)
    for i in range(rank2 - 1, -1, -1):
        root[i] = root[i + 1] * root[i + 1] % mod
        iroot[i] = iroot[i + 1] * iroot[i + 1] % mod
    rate2 = [0] * max(0, rank2 - 1)
    irate2 = [0] * max(0, rank2 - 1)
    prod = 1
    iprod = 1
    for i in range(rank2 - 1):
        rate2[i] = root[i + 2] * prod % mod
        irate2[i] = iroot[i + 2] * iprod % mod
        prod = prod * iroot[i + 2] % mod
        iprod = iprod * root[i + 2] % mod
    rate3 = [0] * max(0, rank2 - 2)
    irate3 = [0] * max(0, rank2 - 2)
    prod = 1
    iprod = 1
    for i in range(rank2 - 2):
        rate3[i] = root[i + 3] * prod % mod
        irate3[i] = iroot[i + 3] * iprod % mod
        prod = prod * iroot[i + 3] % mod
        iprod = iprod * root[i + 3] % mod
    info = [root, iroot, rate2, irate2, rate3, irate3]
    _fft_info[mod] = info
    return info


def _butterfly_values(a: typing.List[int], mod: int) -> None:
    # Radix-4 transform of residues in [0, mod), as in the C++ library.
    root, iroot, rate2, irate2, rate3, irate3 = _info(mod)
    h = atcoder._bit._ceil_pow2(len(a))
    length = 0
    while length < h:
        if h - length == 1:
            p = 1 << (h - length - 1)
            rot = 1
            for s in range(1 << length):
                offset = s << (h - length)
                for i in range(offset, offset + p):
                    left = a[i]
                    right = a[i + p] * rot % mod
                    a[i] = (left + right) % mod
                    a[i + p] = (left + mod - right) % mod
                if s + 1 != (1 << length):
                    rot = rot * rate2[atcoder._bit._bsf(~s)] % mod
            length += 1
        else:
            p = 1 << (h - length - 2)
            rot = 1
            imag = root[2]
            for s in range(1 << length):
                rot2 = rot * rot % mod
                rot3 = rot2 * rot % mod
                offset = s << (h - length)
                for i in range(offset, offset + p):
                    a0 = a[i]
                    a1 = a[i + p] * rot % mod
                    a2 = a[i + 2 * p] * rot2 % mod
                    a3 = a[i + 3 * p] * rot3 % mod
                    a1na3imag = (a1 + mod - a3) * imag % mod
                    a[i] = (a0 + a2 + a1 + a3) % mod
                    a[i + p] = (a0 + a2 + 2 * mod - a1 - a3) % mod
                    a[i + 2 * p] = (a0 + mod - a2 + a1na3imag) % mod
                    a[i + 3 * p] = (a0 + 2 * mod - a2 - a1na3imag) % mod
                if s + 1 != (1 << length):
                    rot = rot * rate3[atcoder._bit._bsf(~s)] % mod
            length += 2


def _butterfly_inv_values(a: typing.List[int], mod: int) -> None:
    root, iroot, rate2, irate2, rate3, irate3 = _info(mod)
    h = atcoder._bit._ceil_pow2(len(a))
    length = h
    while length:
        if length == 1:
            p = 1 << (h - length)
            irot = 1
            for s in range(1 << (length - 1)):
                offset = s << (h - length + 1)
                for i in range(offset, offset + p):
                    left = a[i]
                    right = a[i + p]
                    a[i] = (left + right) % mod
                    a[i + p] = (left + mod - right) * irot % mod
                if s + 1 != (1 << (length - 1)):
                    irot = irot * irate2[atcoder._bit._bsf(~s)] % mod
            length -= 1
        else:
            p = 1 << (h - length)
            irot = 1
            iimag = iroot[2]
            for s in range(1 << (length - 2)):
                irot2 = irot * irot % mod
                irot3 = irot2 * irot % mod
                offset = s << (h - length + 2)
                for i in range(offset, offset + p):
                    a0 = a[i]
                    a1 = a[i + p]
                    a2 = a[i + 2 * p]
                    a3 = a[i + 3 * p]
                    a2na3iimag = (a2 + mod - a3) * iimag % mod
                    a[i] = (a0 + a1 + a2 + a3) % mod
                    a[i + p] = (a0 + mod - a1 + a2na3iimag) * irot % mod
                    a[i + 2 * p] = (a0 + a1 + 2 * mod - a2 - a3) * irot2 % mod
                    a[i + 3 * p] = (a0 + 2 * mod - a1 - a2na3iimag) * irot3 % mod
                if s + 1 != (1 << (length - 2)):
                    irot = irot * irate3[atcoder._bit._bsf(~s)] % mod
            length -= 2


def convolution(mod: int, a: typing.List[typing.Any],
                b: typing.List[typing.Any]) -> typing.List[typing.Any]:
    n = len(a)
    m = len(b)

    if n == 0 or m == 0:
        return []

    assert 1 <= mod

    # Residues as Modint(value).val() gives them; the transform works on
    # plain integers with the C++ library's radix-4 butterflies.
    a2 = [value % mod for value in a]
    b2 = [value % mod for value in b]

    if min(n, m) <= 60:
        if n < m:
            n, m = m, n
            a2, b2 = b2, a2
        ans = [0] * (n + m - 1)
        for i in range(n):
            x = a2[i]
            for j in range(m):
                ans[i + j] = (ans[i + j] + x * b2[j]) % mod
        return ans

    z = 1 << atcoder._bit._ceil_pow2(n + m - 1)
    a2 += [0] * (z - n)
    b2 += [0] * (z - m)
    _butterfly_values(a2, mod)
    _butterfly_values(b2, mod)
    for i in range(z):
        a2[i] = a2[i] * b2[i] % mod
    _butterfly_inv_values(a2, mod)
    iz = atcoder._math._inv_gcd(z, mod)[1]
    return [a2[i] * iz % mod for i in range(n + m - 1)]


def convolution_int(
        a: typing.List[int], b: typing.List[int]) -> typing.List[int]:
    n = len(a)
    m = len(b)

    if n == 0 or m == 0:
        return []

    mod1 = 754974721  # 2^24
    mod2 = 167772161  # 2^25
    mod3 = 469762049  # 2^26
    m2m3 = mod2 * mod3
    m1m3 = mod1 * mod3
    m1m2 = mod1 * mod2
    m1m2m3 = mod1 * mod2 * mod3

    i1 = atcoder._math._inv_gcd(mod2 * mod3, mod1)[1]
    i2 = atcoder._math._inv_gcd(mod1 * mod3, mod2)[1]
    i3 = atcoder._math._inv_gcd(mod1 * mod2, mod3)[1]

    c1 = convolution(mod1, a, b)
    c2 = convolution(mod2, a, b)
    c3 = convolution(mod3, a, b)

    c = [0] * (n + m - 1)
    for i in range(n + m - 1):
        c[i] += (c1[i] * i1) % mod1 * m2m3
        c[i] += (c2[i] * i2) % mod2 * m1m3
        c[i] += (c3[i] * i3) % mod3 * m1m2
        c[i] %= m1m2m3

    return c
