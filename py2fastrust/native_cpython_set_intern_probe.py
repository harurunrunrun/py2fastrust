"""Fresh CPython CodeType metadata for uniquely sourced frozen string sets.

Only the reconstruction decision crosses into native emission. The Python
source is parsed and compiled without executing its resulting code object.
"""
import ast
from functools import lru_cache
import sys
from types import CodeType


# Keep this probe independent of imports that would populate the target's
# intern pool. Its own compiler-created strings are excluded from certificates.
PROBE = """
import sys

def walk_ast(node):
    yield node
    for field in node._fields:
        value = getattr(node, field)
        for child in value if isinstance(value, list) else (value,):
            if hasattr(child, '_fields'):
                yield from walk_ast(child)

def walk_constants(container):
    for item in container:
        if isinstance(item, code_type):
            yield from walk_constants(item.co_consts)
        else:
            yield item
            if type(item) is tuple:
                yield from walk_constants(item)

tree = compile(sys.stdin.read(), '<pytors-set-origins>', 'exec', 1024, dont_inherit=True)
nodes = tuple(walk_ast(tree))
literals = {}
for node in nodes:
    if type(node).__name__ == 'Constant' and type(node.value) is str:
        literals[node.value] = literals.get(node.value, 0) + 1

# A dead folded string expression may supply a same-valued leaf before
# CodeType interning, even if no such constant survives in the bytecode.
if any(type(node).__name__ in ('BinOp', 'Subscript') and
       any(type(child).__name__ == 'Constant' and type(child.value) is str
           for child in walk_ast(node)) for node in nodes):
    raise SystemExit

code = compile(tree, '<pytors-set-origins>', 'exec', dont_inherit=True, optimize=0)
code_type = type(code)
constants = tuple(walk_constants(code.co_consts))
strings = [item for item in constants if type(item) is str]
frozen = {}
for item in constants:
    if type(item) is frozenset and all(type(key) is str for key in item):
        frozen.setdefault(item, []).append(item)

for node in nodes:
    if type(node).__name__ != 'Set':
        continue
    if not all(type(child).__name__ == 'Constant' and type(child.value) is str for child in node.elts):
        continue
    words = tuple(child.value for child in node.elts)
    if len(words) != len(set(words)) or any(literals[word] != 1 for word in words):
        continue
    original = {word: word for word in words}
    if any(item in original and item is not original[item] for item in strings):
        continue
    if any(getattr(other, 'name', None) in words or getattr(other, 'module', None) in words for other in nodes):
        continue
    raw = frozenset(words)
    candidates = frozen.get(raw, ())
    if len(candidates) != 1:
        continue
    actual = candidates[0]
    reconstruct = any(word is not original[word] for word in actual)
    expected = frozenset(tuple(raw)) if reconstruct else raw
    if tuple(actual) == tuple(expected):
        print(node.lineno, node.col_offset, node.end_lineno, node.end_col_offset, int(reconstruct))
"""


@lru_cache(maxsize=1)
def probe_names():
    """Exclude identifiers and literals the metadata driver itself interns."""
    names = set(dir(ast))

    def collect(value):
        if isinstance(value, CodeType):
            names.update(value.co_names)
            names.update(value.co_varnames)
            names.update(value.co_cellvars)
            names.update(value.co_freevars)
            collect(value.co_consts)
        elif isinstance(value, (tuple, frozenset)):
            for member in value:
                collect(member)
        elif type(value) is str:
            names.add(value)

    collect(compile(PROBE, '<pytors-set-metadata>', 'exec', dont_inherit=True))
    return frozenset(names)


def inspect(source):
    if (sys.implementation.name != 'cpython' or sys.version_info[:3] != (3, 14, 4)
            or 't' in sys.abiflags or sys.platform in {'emscripten', 'wasi'}):
        return {}
    import subprocess

    try:
        result = subprocess.run([sys.executable, '-I', '-B', '-c', PROBE],
                                input=source.encode('utf-8'), capture_output=True, timeout=10)
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        return {}
    if result.returncode != 0:
        return {}
    admissions = {}
    try:
        for line in result.stdout.splitlines():
            parts = tuple(map(int, line.split()))
            if len(parts) != 5 or parts[-1] not in {0, 1}:
                return {}
            admissions[parts[:4]] = bool(parts[-1])
    except ValueError:
        return {}
    return admissions


def reconstruction(emitter, node, registry, words):
    unit = registry.constant_origins.source_unit(node)
    if unit.name != '__main__' or not emitter.model.is_module_plan(emitter.plan):
        return None
    if (len(set(words)) != len(words) or any(word in probe_names() for word in words)
            or any(not isinstance(element, ast.Constant) for element in node.elts)):
        return None

    # A separate constant pool may canonicalize equal sets before interning;
    # require this literal to be the sole construction origin.
    from .native_cpython_set_constants import history
    key, _ = history(words)
    inventory = registry.constant_origins.units[id(unit)]
    if len(inventory.groups.get(key, ())) != 1:
        return None

    if not hasattr(registry, 'string_intern_metadata'):
        registry.string_intern_metadata = inspect(unit.source)
    position = node.lineno, node.col_offset, node.end_lineno, node.end_col_offset
    return registry.string_intern_metadata.get(position)
