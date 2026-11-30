"""Selected integer division semantics for fixed-width programs.

``python`` keeps floor division and a remainder with the divisor's sign.
``rust`` uses Rust's truncating ``/`` and ``%`` (the remainder takes the
dividend's sign), which needs no sign correction. Arbitrary-precision
programs always keep Python semantics.
"""
from contextlib import contextmanager
from contextvars import ContextVar

MODES = ('rust', 'python')
_MODE = ContextVar('pytors_arithmetic', default='python')


def rust():
    return _MODE.get() == 'rust'


@contextmanager
def selected(mode):
    token = _MODE.set(mode)
    try:yield
    finally:_MODE.reset(token)


def fold(operator_name, a, b):
    """Constant floor division or remainder under the selected semantics."""
    if not rust():
        return a // b if operator_name == 'FloorDiv' else a % b
    quotient = abs(a) // abs(b)
    if (a < 0) != (b < 0):quotient = -quotient
    return quotient if operator_name == 'FloorDiv' else a - b * quotient


PYTHON_DIVMOD = r'''    let (mut q, mut r) = (a / b, a % b);
    if r != 0 && (r < 0) != (b < 0) { q = q.wrapping_sub(1); r = r.wrapping_add(b); }
    Ok((q, r))'''
RUST_DIVMOD = r'''    Ok((a.wrapping_div(b), a.wrapping_rem(b)))'''
PYTHON_NARROW = r'''            let (mut q, mut r) = (x / y, x % y);
            if r != 0 && (r < 0) != (y < 0) { q -= 1; r += y; }
            return Ok((q as NativeInt, r as NativeInt));'''
RUST_NARROW = r'''            return Ok(((x / y) as NativeInt, (x % y) as NativeInt));'''


def apply(source, integer):
    """Select the runtime divmod body; fixed-width output only."""
    if integer == 'bigint' or not rust() or source is None:return source
    return source.replace(PYTHON_NARROW, RUST_NARROW).replace(PYTHON_DIVMOD, RUST_DIVMOD)
