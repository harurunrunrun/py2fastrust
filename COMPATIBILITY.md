# Compatibility

`match` statements support value (`==`), singleton (`is`), capture, wildcard,
or- and sequence patterns with guards; a capture made before a failing guard
stays bound. A sequence pattern matches lists and tuples (never `str` or
`bytes`), checks the length, then its subpatterns, and a star capture binds a
new list. Or-patterns stage shared captures until the complete pattern
succeeds. Native dictionaries support literal-key mapping patterns, and
source instances support class patterns over their data fields, including
positional patterns with a fixed literal `__match_args__`. Mapping remainders,
dynamic mapping keys, and class patterns that need descriptor extraction
receive positioned diagnostics.

`sum()` over int, bool and float items follows CPython 3.14.4: integers
accumulate exactly until the first float, after which a Neumaier compensated
sum adds floats and converted integers, so `sum([1.0, 1e-17, -1.0])` is
`1e-17`. Float starts are supported for retained iterators and generators. An
empty iterable preserves the start value and, for exact floats, produces a
new float as CPython does.
With a list start, such as `sum(rows, [])`, each list or tuple item is added
with list `+` into a new list; an empty iterable returns the start object
itself, and scalar items raise CPython's concatenation `TypeError`.

`math.gcd(*values)` and `math.lcm(*values)` accept a runtime number of builtin
integer arguments, mixed with ordinary positional arguments.

`literal % values` formats with `d i u x X o e E f F g G s r a c %` directives,
the `- + space 0 #` flags, width and precision, mapped onto the canonical
format specification; argument count and operand type errors keep CPython's
messages. Integer precision is a minimum digit count, as in CPython.
Mapping keys and `*` widths remain positioned diagnostics.

Programs with assignment expressions (`:=`) use the framed path, which binds
them in the enclosing scope, including from comprehensions. Retained generator
expressions with multiple clauses use the same binding cells and evaluate
assignment expressions as their filters and results are reached.

`zip(*iterables)` with a runtime number of arguments takes `iter()` of each
argument when called and yields variable-length tuples. It accepts `strict`
and reports unequal lengths using the same ordered source pulls as direct
`zip` calls. Expanded calls may also be comprehension sources.

`itertools.groupby` follows CPython's groupby/grouper
state: advancing the outer iterator skips the rest of the current group and an
older grouper yields nothing.
The key function, when not None, is called once per pulled element. Source
keys use identity-first equality, including a reached `__eq__` and the truth
protocol of its result. The cursor releases its state borrow before either
callback.

`for` loops and comprehensions over `sys.stdin` or `sys.stdin.buffer` yield
successive `readline()` results, text or bytes with their newlines, until end
of file, through the same buffer as `input()`.
`sys.stdin.readlines()` and `sys.stdin.buffer.readlines()` collect those
remaining lines into a list; a size hint is a positioned diagnostic.
`sys.stdin.buffer.read1()` and `peek()` use shared read-ahead; `readinto()`
mutates a writable `bytearray` or its contiguous writable `memoryview`.
These calls preserve unread bytes for subsequent text and binary reads.
Unix pipe and regular-file behavior is covered by differential tests.

`sys.stdout.buffer.write()` and `flush()` use a byte buffer beneath pending
text. Binary flush keeps the text pending until its ordinary flush or shutdown.
Raw descriptor writes and atexit cleanup retain their order on Unix. Only
closed builtin bytes and bytearray exporters are supported for binary writes.

`math.prod(iterable, start=1)` multiplies integer and boolean values exactly in
the selected integer mode and returns `start` for an empty iterable; float
operands remain positioned diagnostics.

Programs that read `math.pi`, `math.e`, `math.tau`, `math.inf` or `math.nan`
(as module attributes or imported names) use the framed module constants.

`str` and `bytes` `is*()` predicates in framed programs use the same helpers as
ordinary programs for the configured string profile.

`str.ljust`, `rjust`, `center` and `zfill` pad as CPython does (code points in
Unicode mode, bytes in the ASCII profile), and `removeprefix`/`removesuffix`
drop one matching affix. Invalid builtin width, fill and affix values raise
CPython's `TypeError` after argument evaluation, with width checked before
fill. `swapcase`, `capitalize` and `title` follow ASCII case
rules in the default profile and remain positioned diagnostics in Unicode mode.

`itertools.zip_longest` with a fixed number of iterables follows CPython's
pull order: an exhausted iterator is never pulled again and yields `fillvalue`.
Starred argument lists remain positioned diagnostics.

Builtin `input()` sends pending stdout before reading, including when stdin
is a regular file. Empty output buffers require no write.

`open(0)` is a text file over standard input with universal newlines (`\r\n`
and `\r` read as `\n`), supporting `read()`, `readline()`, `readlines()` and line
iteration. A CR-terminated line is available as soon as it can be
distinguished from CRLF, including with an open writer. Because CPython gives it a separate buffer, it is admitted only as a
single `open(0)` evaluated once in a program that does not also use `input()`
or `sys.stdin`. The check follows canonical reader aliases and raw descriptor
reads. Other `open()` calls remain positioned diagnostics.

`sys.maxsize` is `2**63 - 1`, the 64-bit target's `Py_ssize_t` maximum.

`print(..., file=sys.stderr)` writes the rendered line to standard error, and
`file=sys.stdout` behaves as the default; other writer objects remain positioned
diagnostics.

The `string` module's text constants (`ascii_lowercase`, `ascii_uppercase`,
`ascii_letters`, `digits`, `hexdigits`, `octdigits`, `punctuation`, `whitespace`,
`printable`) are available as module attributes or imported names.

Chained assignments with item or attribute targets, such as `p[0] = p[1] = False`,
evaluate the value once and assign it to each target from left to right.

`tuple.count(x)` and `tuple.index(x[, start[, stop]])` compare items in order
with `==`, respecting the search bounds and reporting the original index.

`x in deque` and `x not in deque` compare items in order with builtin equality.

Reading a global name that no statement binds and that is not a builtin raises
CPython's `NameError` (with its traceback) when the read executes.

Copying builtin list backing storage reserves the replacement vector
fallibly. `deepcopy` reads the original list without keeping a second full
temporary buffer, and equality of element references still follows the
copy memo. An unsuccessful backing allocation raises `MemoryError`.

Plain shared source instances can be copied with their original class and
field presence, without invoking their initializer. A shallow copy shares
the field values. Deep copy supports builtin field values and preserves
shared lists through the same memo across fields. Custom reconstruction,
collected instances and other specialized layouts retain positioned diagnostics.

`copy.copy` and `copy.deepcopy` handle builtin lists, tuples and immutable
scalars. Deep copies keep CPython's identity memo, so a list reached twice stays
shared in the copy. Shallow copies of forward list iterators share the list with
an independent position. Shallow `zip` copies share their input cursors and
preserve the strict flag.

`@dataclass` classes are ordinary native instances whose `__init__`, `__eq__`
and `__repr__` follow the decorator's generated methods. Mutable dataclasses
have `__hash__ = None`; dictionary subscript assignment reports `TypeError`
after evaluating the value and key. Hashing frozen dataclasses requires the
generated field hash and produces a positioned diagnostic. A
`field(default_factory=list)` builds a new list for each instance.

When floats are tracked as objects (for example NaN keys in a heap), a float
power whose result is proved real, `pow(x, y)` with such a proof, and
`round(x[, n])` read the float values and produce new float objects.
`%`-formatting with a variable-length tuple converts its items in order and
reports missing or extra items as CPython does.

Dictionary keys and set elements typed `None | int` or `None | str` keep
CPython's hashes (`hash(None)` is constant), so set iteration order matches.

`random.expovariate` uses CPython's formula `-log(1.0 - random()) / lambd` on
the same Mersenne Twister stream; a zero rate raises `ZeroDivisionError`.

`dict.fromkeys(iterable[, value])` inserts keys in iteration order, each mapped
to the same value object. Calls through an instance and saved method references
retain the factory's builtin type. Direct calls also accept fixed tuple
expansion and raise catchable argument errors.

`str.splitlines([keepends])` uses CPython's line boundaries (including `\r\n`,
`\v`, `\f`, `\x1c`-`\x1e`, `\x85`, `\u2028`, `\u2029`); `partition` and
`rpartition` return three strings and reject an empty separator.

`del lst[i]` and `del lst[i:j:k]` on lists follow CPython: an item index outside
the list raises `IndexError: list assignment index out of range`, a zero step
raises `ValueError`, and extended slices remove every selected position.

Item assignment to a tuple, string, bytes, number, `None` or function raises
CPython's `TypeError` after the value, receiver and index are evaluated.

An `...` expression statement is a placeholder with no effect, in functions,
class bodies and module code; using the `Ellipsis` value is a positioned diagnostic.

`chr()` converts integer code points and reports CPython 3.14's `ValueError`
for values outside `range(0x110000)`. Canonical `ascii(chr(value))` escapes
all valid code points, including lone surrogates, before constructing native
text. A standalone `chr()` producing a lone surrogate raises
`NotImplementedError` because native text stores Unicode scalar values.

`round()` of a float follows `float.__round__`: ties to even, an int result
without `ndigits`, correctly rounded decimal digits for positive and negative
`ndigits`, and its `NDIGITS_MAX`/`NDIGITS_MIN` bounds. A finite value whose
rounded result overflows binary64 raises `OverflowError`.

Canonical `int.__round__`, `float.__round__`, and their bound methods use
the existing ties-to-even kernels. The methods can be retained and invoked
later. Receiver checks precede signature checks. Supported source
`__index__` methods run only after binding succeeds.

`min()`/`max()` whose candidates mix int and float values, such as distances
initialised with `float("inf")`, use the framed extrema adapter that returns
the original winning object.

Builtin set operators `|`, `&`, `-`, `^` and their in-place forms follow the
CPython 3.14.4 `Objects/setobject.c` algorithms on the CPython-order set table,
including operand-size choices, the difference copy and intersection
shortcuts and dummy compaction, so printing and iteration show CPython's order.
In-place forms keep the target object. Set `==`, `!=`, `<`, `<=`, `>`, `>=`
compare two builtin sets by size and subset. The named methods `union`,
`intersection`, `difference`, `symmetric_difference`, their `_update` forms,
`issubset`, `issuperset` and `isdisjoint` with one set argument use the same
algorithms. Other operand types and several method arguments remain positioned
diagnostics.

`functools.partial` retains a typed callable and immutable arguments. It
uses the captured positional prefix and the call-time keyword overrides
when binding the target signature. Nested partial flattening, mutable
capture payloads and wrapper attribute mutation remain diagnostics.

`functools.cache` and `functools.lru_cache` decorate module functions
defined once at top level and called directly with all parameters passed
positionally. A cache hit skips the function frame. Only successful results
are stored. Keys are int, bool, str, `None`, or tuples of them. Results are
immutable scalars or tuples, and runtime-length tuples retain their identity
on hits. The function may live in an imported source module.
`lru_cache` accepts a constant integer or `None` for `maxsize`, including the
default 128, and `typed=False`. A positive size uses average constant-time
lookup and recency updates. Zero disables storage. `cache_clear()` and
direct reads of `cache_info()` fields are supported. Dynamic capacity,
`typed=True`, wrapper-object introspection, and unsupported key or result
layouts remain positioned diagnostics.

`sys.setrecursionlimit` with a closed integer constant from 1000 to
`2**31-1`, such as `10**6` or `1 << 25`, keeps a program without recursive
calls on the ordinary native path.

`try` statements with `except`, `else` and `finally` clauses run natively on
the framed path. Handlers name canonical builtin exception classes, or tuples
of them, and catch every builtin subclass, including errors raised by builtin
operations such as `int`, indexing, `input` at end of file and recursion
limits. `return`, `break` and `continue` leave protected regions after
`finally` runs; an error raised by a handler or `finally` keeps the handled
error as its context. Exit requests are not caught by `except Exception`.
`except ... as name` supports `print(name)`, `str(name)`, and plain f-string
fields inside the handler. Typed exception payloads also support `name.args`
and retained exceptions support `name.__suppress_context__`. Other uses of
the caught object, including metadata reads in escaping scopes, catch-all
handlers in programs that call `exit()`, suspension inside `try`
and control transfer out of `finally` remain positioned diagnostics.

Explicit `KeyError` construction uses `repr` for a single argument. Native
`OSError` supports the Linux errno-based subtype, filename formatting and
normalized `args`. Explicit `UnicodeDecodeError` on bytes preserves the
encoding, byte object, positions and reason for typed handlers. Mutable
exports and non-Linux errno mappings need additional adapters.

Module-level source exception classes in the main module can derive from
supported native exception classes. An ordinary `__init__` can populate
plain typed fields, and caught handlers read those same fields. The
initializer runs with its original argument binding and may be inherited.
Custom exception methods, escaped initializer receivers, nonliteral
defaults, other bases, and rebound class names remain positioned diagnostics.

Ordinary typed lists support `in` / `not in` for integer, boolean, text,
bytes, tuple and `None` elements after evaluating the item and then the list.
Float and other identity-dependent element/item pairs remain positioned
diagnostics. `name += iterable` on a list extends the same object in place, so
aliases observe the change; `list.extend` and `+=` accept borrowed list
arguments and shared rows. A list display of literal constants may be repeated
into a wider element slot, such as `[None] * n` later holding lists, when no
alias of a stored list must be preserved; indexed reads of such `list | None`
elements remain positioned diagnostics. Framed `list.count`, `index` and `remove` use the same identity-then-equality
test as membership, so a NaN element matches its own object only. Framed statement blocks no longer
emit doubled braces or blank lines for empty statements.

Exact boolean singleton `is` / `is not` comparisons retain native bool
values and the bool/int tag of finite numeric alternatives. `True` and `1`
remain distinct objects even when they compare equal. Ordinary native chains
capture each operand once and preserve short-circuit evaluation, including
mixed equality/ordering operators. The framed path uses the same singleton
proof. General integer-object identity, including two alternatives that may
both hold integers, remains a positioned diagnostic.

The language target remains Python 3.14. The public CLI and API now require
direct typed Rust generation. If that implementation is missing, they return a
source-positioned `E006` diagnostic and no Rust file. They never select the
retained general backend. `--no-optimize` disables optional helper pruning and
keeps the same direct generation path.

Repeated diagnostic filenames can share generated Rust constants when this
reduces the retained source size. Pooling runs after helper and Unicode-data
pruning, handles only compiler-registered location references, and preserves
the exact filename and function/generator scope. User string literals, format
strings and source text keep their original values. Unused entries emit no
constant, and short or unprofitable references retain their inline form.

## Current public direct path

Proved integer/boolean, string, and f64 scalars, BigInt scalar arithmetic and
functions, integer containers, compatible branches/loops, scalar functions and
selected competitive-programming input/BFS patterns are implemented. This is
an incomplete subset of the required Python language. Remaining closure lifetime
cases, exception handlers, general object models, advanced generator protocols,
dynamic execution, import reflection/reloading and many mixed-type/alias cases
still require direct lowering. An `E006`
diagnostic makes that gap explicit; it does not satisfy the missing feature.

Source generator functions with statement `yield` compile to concrete typed
Rust frames. Numeric and builtin-container locals, ordinary branches and
`while`/`for` loops, `next` with defaults, iteration and shared cursors are
supported. Creation captures bound arguments/defaults without executing the
body; global reads occur at each original pull. Only entry and post-yield
resumption points select frame states; ordinary operations and loops remain
native structured Rust. Iterator sources retained by suspended loops participate
in ownership validation. Generator exhaustion and PEP 479 exception chaining
retain their separate behavior.

Source generators retain shared `bytearray` and `array.array` storage across
suspension. Indexing and retained forward or reverse buffer iterators see
mutations to the original object.

Typed source-generator frames can own their real local and enclosing lexical
environments. Captured parameter cells are initialized at generator creation;
the body and nonlocal mutations still run only on pulls. Every resume restores
owned environment handles, preserving aliasing, live rebinding, deletion,
mutable defaults and partial consumption without suspending Rust borrows.
Captured locals use those cells alone rather than duplicate frame slots.
Iterator-to-environment ownership edges participate in the existing cycle
checks. Callable/iterator payloads, unsafe object ownership and genuine closure
cycles remain explicit boundaries.
A class-field path from the retained instance to a collected cycle still needs
a suspended collector-root adapter. Independent classes do not affect this proof.

Statement-yield source generators accept direct `send(None)`, `close()`,
and `throw(exception)` with a supported exception instance. Statement
`yield from` can retain a live builtin list cursor. Its factory still creates
a generator when all yields are unreachable. The cursor representation uses
the generator’s qualified name and identity. Expression yields,
other delegated inputs, unsupported terminal return types, nested exception
regions, and cleanup bodies that suspend or transfer loop or function control,
opaque retained payloads and recursive resume regions retain positioned
diagnostics. An ordinary `try/finally` preserves one pending nonsuspending
cleanup and runs it during normal resume, exception propagation, `close()`
or `throw()`. Explicit exception raises close the frame.
Ordinary call-depth elimination is withheld for reached suspended source frames
until its lifetime proof covers suspension. Unreachable generator declarations
do not disable that optimization for ordinary reached functions.

Ordinary source `__iter__` methods returning a registered native cursor work
through builtin iterable consumers, comprehensions, unpacking and supported
collection/iterator constructors. The returned cursor keeps its original
identity and shared position. Yield-based methods retain owned source-instance
handles across suspension when their ownership graph is safe; borrowed/GC
captures and ownership cycles remain guarded. Manual `__next__` protocols,
alternate `__iter__` descriptors and unresolved/noniterator results remain
explicit diagnostics. Other class protocols retain their separate boundaries.

When a source class supplies `__getitem__` and has no `__iter__`, forward
iteration calls its original method with successive nonnegative indices.
`IndexError` and `StopIteration` exhaust the shared cursor and release its
source. Other errors propagate and the next pull retries the same index.
Unpacking shares this cursor and preserves the starred remainder length-hint
callback after the fixed prefix.

Ordinary source `__len__` methods serve `len()`, truth fallback, conditions and
boolean operators; `__bool__` takes precedence and must return an actual bool.
Length results require integer/index-compatible values, nonnegative values and
an index-sized result. Original source callbacks, mutations and exceptions keep
their evaluation order. Custom returned `__index__` objects, inherited slot
lookup and nonfunction special-method descriptors remain explicit diagnostics.
`list(source)` and `sorted(source)` consult the original source length after
creating its iterator, suppress only `TypeError` from this hint, and check its
allocation size. `tuple(source)` follows the returned iterator without an extra
original-source length callback. User-defined cursor `__next__` and
`__length_hint__` protocols remain unsupported and are diagnosed.

Ordinary source `__reversed__` methods run once and return their actual value,
including shared cursor/list identity. The result is not prematurely checked for
iteration: its consumer decides whether it is iterable. Custom sequence fallback
through `__len__`/`__getitem__` remains a separate unsupported reverse adapter.


Implicit lexical `__class__` reads in ordinary source methods use the official
scope owner and a private cell in the captured defining-module generation. The
cell receives the actual class object when creation succeeds, before public
name binding. Class aliases, saved methods, nested functions and class-name
replacement/deletion preserve that lexical identity; local/parameter/global
uses of the same spelling keep their own bindings. An early method call during
class-body execution keeps the empty-cell `NameError`. Mutable nonlocal class
cells and repeated/local class definitions retain explicit implementation
boundaries.

Single inheritance between module-level source classes is native when a class
names one base class defined earlier in the same module or imports one stable
class declaration directly from a linked source module. Attribute lookup
follows the static MRO: an inherited method is the base's function object
called with the subclass receiver, an inherited class
attribute is the base's namespace slot, and special data names stay per class.
Zero-argument `super()` in plain methods binds the next class's method to the
receiver (`super().__init__()` without arguments reaches `object`).
A classmethod can call an inherited classmethod through `super()` with
the actual class as `cls`. The base function reads the globals of its
defining module.
Immediate calls bind keyword-only arguments and expand supported positional
iterables or literal keyword dictionaries.
`isinstance` and its branch narrowing match subclass instances. Literal
`__slots__` accumulate along the static hierarchy. An ancestor with an instance
dictionary lets its descendants store additional fields. Direct assignment to
a missing attribute on a fully slotted instance raises the ordinary
`AttributeError` after evaluating the assigned value and receiver. Duplicate, shadowed
or class-side slot descriptors, writes that replace an inherited method through a
subclass, `super()` in nested scopes or static methods, and multiple or
dynamically selected bases remain positioned conversion errors.

The first live MRO slot determines descriptor binding. A subclass's own
ordinary class value hides a base property. Annotation-only declarations do
not publish a class value. Deleting a subclass's own data slot exposes the
next live class attribute for class and instance reads. A property reached
after deletion takes precedence over an existing instance field. Dynamic
fallback to inherited methods and non-property descriptors remains positioned.
Assigning inherited ordinary class data through a subclass preserves the base
value and creates a subclass slot. Descendants see the nearest live slot,
while deleting through a subclass without its own value raises
`AttributeError`.

Canonical `vars(instance)` retains the ordinary source instance for live
lookup by a literal field name. Absent and deleted fields raise `KeyError`,
and fully slotted instances raise `TypeError`. General namespace mutation
and iteration retain positioned diagnostics.

`__name__`, `__qualname__` and `__module__` of a source class, read through the
class or through `type(instance)`, are constants of its class statement unless
the class body binds that name itself.
Plain source classes also expose `__doc__`. Their `__bases__` and `__mro__`
tuples retain the actual class references for the known single-inheritance
chain, including builtin `object`.
`__name__` and `__qualname__` of source functions and lambdas are the compiler's
names of their definitions (including `<locals>` and class prefixes); writing
them, and reading them through bound methods, remain positioned diagnostics.


Local `is None` / `is not None` predicates refine the actual official binding
within statements and conditional expressions. A proved reachable arm
still evaluates the original test for side effects. Direct local truth guards exclude `None` only from
the true branch; empty containers remain possible on the false branch. Normal
reassignment retires the older point fact, mutable values keep their aliases,
and captured locals with descendant writers retain conservative storage.
Missing local bindings remain distinct from actual `None`. Newly specialized
bodies reach a fair fixed point before still-empty list storage is finalized
with an uninhabited element kind. Range truth compares its immutable endpoints
and step sign, including ranges whose length cannot fit a machine index. Native
indexing is constant time, handles negative and boolean indices, and checks
against the full logical length.

Attribute loads and calls preserve an original receiver with no normal result:
lookup and argument expressions are never reached after that receiver fails.
This is a point fact, cleared on every revisit when producer data becomes live;
actual `None` and unsupported live receiver protocols retain their own behavior.
The shared analysis selects typed frames for reached uninhabited attribute
receivers, and the frame model independently proves that prefix before lowering.
Generator-produced mutable tuple fields can consequently reach normal list
operations once their actual element schemas settle, preserving shared aliases.


Builtin list slice assignment supports insertion, replacement, removal and
extended slices through captured original targets. RHS expressions precede
receiver/bound expressions; bound expressions run left to right before step,
start and stop conversion. Zero steps fail before lower-bound conversion.
Registered iterable RHS values are fully materialized before mutation, keeping
self-assignment snapshots, shared element identity, callback mutations and
partial exceptions. Normalization uses the receiver length after iteration;
extended slices check replacement length before storing elements. Checked
remaining-size hints handle actual forward/reverse range cursors without
calling the original source object's `__len__`.

Augmented slice references capture the original receiver and bounds once;
addition accepts the usual typed list-extension inputs, including tuples and
ranges. Integral repetition is supported. Custom bound `__index__` and
escaping generator expressions retain specific diagnostics. Finite builtin list index alternatives preserve
runtime type errors; fused augmented stores require an integral index, and an
uninhabited target read stops before RHS evaluation.

Typed-frame list concatenation and builtin-list `+=` retain their actual
element producers in the shared storage constraints. A later concatenation
can widen the physical element carrier used by an earlier cursor without
losing that producer during subsequent append analysis. Fixed tuples and
runtime-length tuples remain distinct payloads; nested mutable elements keep
their existing shared handles. This does not change iterator evaluation order
or add support for custom `__iadd__` protocols.

Indexed stores through finite alternatives of a mutable builtin list and
source, bound-method or builtin-function references retain operand order and
list aliases. Selecting a callable raises its actual Python assignment error;
an augmented read error occurs before the RHS. This capability requires a real
mutable list alternative. Pure callable targets, custom index protocols and
arbitrary metaclass assignment keep separate proof boundaries. General
function-object display and some module-member reference contexts still require
additional native protocols.

Indexed method/data demands wait for already reached source initializers and
callee effects to receive fair analysis. Only a stable verification sweep can
release a blocked consumer; ancestor dependencies never wait on their own
completion. The proof tracks actual callable targets, arguments, captured cells,
class schemas and opaque iterator payload types. Field types come from original
stores, and absent fields retain their real bound-method fallback. Unknown
producers retain positioned diagnostics.

Indexed-store rejection also waits for already reached source callees to finish
their fair type/effect analysis. This includes list elements that provisionally
contain scalar placeholders before a helper establishes their actual list
alternatives. Supported stores contribute their normal constraints first;
unresolved index/value schemas never supply a guessed receiver or runtime value.
Final unsupported targets remain positioned diagnostics, and generated stores
retain Python's evaluation order and runtime scalar-arm errors.

Retained ranges support ordinary and extended slicing, including negative
steps, nested slices and counts larger than `usize` or signed machine indices.
The adapter uses exact structural counts and preserves the selected integer
policy for source values and bounds. In fixed-width modes the composed range
start, stop and step must remain representable: otherwise slicing raises a
positioned `OverflowError`, including endpoint alignment for empty/full slices.
BigInt mode composes these fields exactly. Range iterators remain distinct
from range values and do not gain a slicing protocol.

Fixed-target unpacking of finite builtin list/tuple type alternatives checks
length and snapshots values into Rust locals before storing any target. It
releases a list's temporary lease before targets can mutate that list, retains
shared element identity, and avoids allocating iterator wrappers for this
operation. Noniterable alternatives keep their runtime `TypeError`; starred
targets and custom iteration keep their existing protocol paths.

Proved missing attributes on closed builtin values raise `AttributeError` at
the original lookup, including specialized source-function frames. The receiver
runs once before call arguments; a lookup with no normal result prevents all
argument evaluation, including positional and keyword spreads. Actual `None`
callee values still evaluate arguments before their call `TypeError`. General
keyword-mapping expansion and unproved descriptor/member protocols retain
positioned diagnostics.

Typed iterator construction preserves an operand with no normal result through
the original failing expression, rather than treating it as an empty iterable.
Pending source results can still widen at the semantic fixed point. A finite
attribute adapter is used only while its current receiver point fact still
proves that attribute family, so provisional missing lookups do not override
later source-method binding.

In i128 mode, a primitive remainder can use native i64 arithmetic when the
exact value before `%` and its constant divisor are both proved to fit i64.
The proof combines scalar intervals, range bounds, literal-container values
and guards that remain valid at that read. Any enclosing writer blocks older
guards, including writes in operands, call arguments and control prefixes.
Original operand evaluation and i128 wrapping before the remainder are
retained. A small remainder alone never proves that an earlier product fits;
unknown, wider or custom-operator values keep the ordinary native i128 path.

Ordinary source `__str__` and `__repr__` methods now serve direct string/repr
calls, printing and supported formatting consumers through their original
function references. Plain same-class function aliases retain identity and
publication order. Print captures argument expressions before formatting them,
but converts and writes each argument in Python order without holding an I/O
borrow across callbacks. Lists release element leases around source repr calls
and observe later mutations; list and dynamic-tuple recursion guards retain the
original container identity and unwind on errors.

Unsupported descriptor/publication replacements, custom mapping/deque repr
callbacks and recursive fixed-tuple/NamedTuple display without stable tuple
identity remain specific diagnostics. Nonrecursive supported tuple displays
retain ordinary formatting and source-method return-type errors.

Membership expressions call a directly defined source `__contains__` method
with the original owner and item. Operand evaluation, callback side effects,
chained-comparison short circuits and `not in` negation preserve Python order.
Builtin return values use their normal truth conversion; source-instance
results call the original `__bool__` or `__len__`, preserving callback effects
and strict return checks. The same truth callbacks serve rich-sort comparisons.
Python 3.14 `NotImplemented` truth conversion raises `TypeError`. When
`__contains__` is absent, a typed source `__iter__` or `__getitem__` cursor
yields one item at a time. Identity is checked before item-to-needle equality
and iteration ends at the first match. Unsupported descriptors and replaced slots retain
positioned diagnostics.


Source indexed reads, stores and augmented assignments call ordinary original
`__getitem__`/`__setitem__` functions with native typed values. A store ignores
the setter return only after the callback runs. Augmented assignment captures
the receiver, key and getter value before evaluating the right operand, then
performs the operation and setter in order. Rebinding a receiver/key name during
the right operand does not redirect the store. Returned lists preserve sharing;
`IndexError` retains its `LookupError`/`Exception` hierarchy. Same-class slot
aliases retain their original function identity. Unsupported descriptors,
replacements, slice-key protocols and indexed deletion remain diagnostics.


Canonical `bytes()` and `bytes(count)` use checked native allocation; a bytes
source retains its immutable value. Constructor aliases use the same binding
proof. All arguments run before count/type errors, and counts are checked
against the target index width before negative-count rejection. Text encodings,
keyword arguments, iterable sources and custom conversion protocols remain
specific diagnostics.


Indexed deletion of native dictionaries, defaultdicts and Counters preserves
receiver/key evaluation order and shared mapping identity. Queries use the
existing builtin key hash/equality layouts; deleting a missing ordinary key
raises `KeyError`, while Counter deletion retains its missing-key behavior.
Default factories are not invoked. Live iterators observe the mapping mutation.
Finite alternatives with dictionary, list, array and bytearray receivers
dispatch through the selected storage. Custom and floating key protocols
retain specific diagnostics.


Canonical `array.array` with a literal typecode or a private lexical binding
whose stores all assign the same text uses target C-width
`Vec<T>` storage behind a shared handle. Numeric construction, raw native-endian
bytes, indexed reads/stores, forward/reverse cursors, slice reads and writes,
repetition,
concatenation and the implemented mutation/conversion methods retain sharing
and checked conversions. Supported codes are `bBhHiIlLqQfd` and `w` (Py_UCS4
storage read as one-character strings, with str initializers, `tounicode`,
`fromunicode` and the `chr()`/UTF-32 errors of invalid code points); the
deprecated `u`, varying typecodes, buffer exports and
unlisted object conversion protocols remain specific diagnostics.
An array's bound `__getitem__` retains the original buffer and accepts builtin
integral indices, including as a typed callback such as a `min` key.
Array slice assignment accepts an array with the same typecode. Contiguous
slices may grow or shrink. Extended slices accept a replacement of the
same length or an empty array to delete the selection. Writes preserve
receiver aliases, including self-assignment.

Known failing builtin subscripts have no normal result in native flow analysis.
Eager tuple construction and ordinary assignment retain the original evaluated
prefix and error, then omit unreachable stores/statements. Point facts are
recomputed when inputs widen; Python `None` remains a real value. This does not
resolve every recursive or temporally changing container type constraint.


`bytes.maketrans` and `bytearray.maketrans` build 256-byte tables from `bytes` or
`bytearray` inputs. Other buffer exporters remain positioned diagnostics.

Canonical `bytearray` values use a distinct shared `Vec<u8>` carrier. Empty,
integer-count, bytes/bytearray-copy and admitted integral-iterable constructors,
index reads/stores, read slices and contiguous/extended slice assignment retain
byte validation, sharing and Python evaluation order. Slice RHS values are
materialized before mutation, and bounds use the receiver length after source
callbacks. Repetition, concatenation, append, bytes/bytearray extend, clear, copy,
reverse, forward/reverse cursors and builtin display/numeric consumers are
supported. Immutable bytes concatenation and repetition retain raw octets,
including NUL and non-ASCII values, and use checked native lengths/allocation.
Integral repetition counts follow the selected integer-width policy, then the
checked native index conversion; negative counts produce empty bytes and
out-of-range counts raise even for an empty source. Augmented immutable bytes
assignment rebinds its target without changing earlier content aliases.
Finite bytes/None and integral/non-integral operands use the same concrete
operations or ordered Python type errors. Bytes/bytearray concatenation keeps
the existing mutable-buffer snapshot and result-kind rules. Observing immutable
bytes identity and finite bytearray buffer-operand dispatch remain positioned
diagnostics rather than inferred object identities or invented type errors.
Bytearray slices support `+=` with supported buffers and `*=` with integers.
The original target and bounds are captured once, and writeback normalizes
the bounds against the buffer length after RHS effects.
Encoding overloads, custom indices, external buffer exports, slice deletion,
generic iterable extend and generator-expression collectors
remain explicit diagnostics. Source generator-function iterables use the
existing typed cursor.

Native real/complex power results support addition and subtraction with builtin
int/bool/float and complex leaves. Both source operands evaluate before ordered
numeric conversions, including BigInt conversion errors. Finite real/complex
alternatives retain their actual runtime result. Complex exponentiation accepts
the existing typed builtin int/bool/float/complex leaves through both `**` and
canonical saved/keyword `pow` calls. It preserves ordered conversions, zero and
non-finite cases, checked numeric errors, and original ternary power-slot
precedence when a modulus is provided. Complex ordering against closed builtin
operands raises the corresponding runtime `TypeError`, including paths through
`min`/`max`; no sign or reachability assumption removes a complex alternative.
Official AST complex literals retain their raw binary64 components, including
signed zero, subnormal values and overflowing imaginary tokens. Imaginary
tokens are floating values and do not undergo the selected integer wrapping.
Unary `+`/`-`, truth/display, existing arithmetic and `abs` accept these concrete
leaves. Complex `abs` returns a real norm, preserves infinity/NaN rules and
raises on finite-input norm overflow. Demanded float identity wraps that actual
real result; the embedded complex components remain raw binary64 values.
`complex()` with up to two int/bool/float arguments (or one complex), and the
`real`, `imag`, `conjugate()` and `__abs__()` members, are lowered.
Explicit magnitude uses the same typed operation as builtin `abs()`. Equality/identity,
other complex arithmetic and nonempty numeric formatting remain explicit
boundaries.
Mixed real/complex addition and subtraction retain the imaginary zero's sign,
including the side of a subsequent fractional-power branch cut.


Fixed-module star imports bind the original source export values into the actual
importing namespace. Declared public names preserve runtime presence, so absent
conditional exports do not overwrite existing bindings. Protected literal
`__all__` sequences retain order, duplicates, private names and partial-binding
errors; package from-lists preload children before importer bindings. The
original AST nodes and official scope owners are retained. Computed/observably
mutable export sequences, module attribute hooks, undeclared late public exports
and canonical modules lacking complete export inventories remain diagnostics.

Canonical `from math import *` publishes all 62 Python 3.14.4 public names:
57 actual builtin callable identities and `pi`, `e`, `tau`, `inf`, `nan`.
Imports preserve source overwrites, saved aliases, repeated imports and module
member replacement. Constants are initialized once in the cached module;
identity-aware NaN allocation is checked in its fallible import lifecycle.
Direct `from math import pow` binds the math callable over the builtin
at that source position, so calls after the import return a float.
Unused exports do not demand numerical operation kernels. Callable inventory
does not imply every operation is implemented: an unsupported invocation names
the actual API, such as `math.sin` or `math.pow`, in its positioned diagnostic.
Complete namespace observers and dynamic export changes remain diagnostics.
Supported math functions read the numeric value of captured floats and retain
the identity of each float result when containers require it. This also
applies to math functions reached through source re-exports.

Immediate builtin list `append` supports finite receivers with different list
element layouts. Every selected list retains its original shared handle and
allocation schema. Receiver capture precedes argument callbacks and rebinding;
arguments run once before builtin arity/keyword errors. Saved list method
objects and mixed list/non-list method families remain explicit boundaries.

Saved builtin mapping methods retain their original receiver and lookup
identity, including temporary dictionaries passed to `map`. Native adapters
cover dictionary-family `__getitem__`, `get` and `setdefault`, with original
argument/error order and defaultdict/Counter behavior. Ordinary Python functions
stored in class slots bind the actual instance when read; class reads and
instance-dictionary function values keep their own descriptor behavior. Bound
method equality uses the actual function and receiver identities.
An immediately invoked, statically resolved instance method keeps its private
bound-call payload on the Rust stack. Saved or observable method values retain
their normal object identity.

Fresh builtin `list(set_value)` materializations support a subsequent total
builtin sort when allocation and binding analysis proves that traversal order
cannot be observed first. The proof follows private aliases and source helper
parameters; published namespace aliases require a nonfallible continuation
until ordering. Captures, callbacks, escapes and cleanup paths that can expose
the original order retain a specific unsupported diagnostic. Generic observable
set iteration remains unfinished.

Canonical `random` exports `seed` (integer/None), `random`, `getrandbits`,
`randrange`, `randint` and `shuffle` use shared native MT19937 state. Seeded
streams match the tested CPython 3.14 implementation; rejection sampling uses
exact structural values before public integer-policy normalization. Numeric
lists/arrays support shuffle. `choice` and `sample` (without `counts`) on
ranges, lists and tuples follow CPython's selection, including its set-size
threshold between pool swaps and rejection. Other seed encodings, generator objects and
unimplemented exports retain explicit diagnostics; a partial adapter never
stands in for the module's complete star-import namespace.

Literal-proved while-loop conditions preserve their real normal exits. An
infinite loop with no reachable outer break does not invent an implicit `None`
return; nested breaks remain owned by their own loops. Loops omitted by a false
literal retain official unbound-local errors. Effectful/computed tests keep
conservative control-flow analysis.
Normal function and method completion contributes a stable actual `None`
producer through the same directional result flow as explicit returns. Final
validation preserves that producer after zero-trip or exhausted source loops;
refreshing an explicit return cannot narrow away the implicit return. Lambdas
and generator yield protocols retain their separate completion rules.

F-strings lower their original `JoinedStr` and `FormattedValue` nodes to native
string construction. Fields, conversions, and dynamic specs run in Python 3.14
order: an explicit `!s`/`!r`/`!a` conversion runs before spec expressions, while
default formatting observes the captured object's state after those expressions.
Debug fields, nested f-strings, canonical `format`/`repr`/`ascii` aliases,
integer/boolean/string/binary64 formatting, and supported container display work
in all integer modes. Nonempty specs for containers raise `TypeError`.
Ordinary source `__format__` methods receive the captured receiver and final
string specification through f-strings, `format()`, and literal `str.format`
and `str.format_map` templates. Implicit formatting checks that the result
is a string. Nonempty complex format specifications and dynamic string
templates remain positioned diagnostics. Unicode format
widths and fills follow the selected string mode; Unicode data is included and
attributed only when its helpers remain reachable.

Canonical `ord` calls accept strings containing one Unicode scalar value and
bytes of length one; invalid lengths raise the corresponding Python `TypeError`.
`bin`, `oct`, and `hex` accept integral and boolean values in every integer mode,
with Python signs and prefixes. Saved aliases, callbacks and class fields use
the same captured-call contract. These operations need no Unicode data tables.
Custom integer-index protocols and unpaired surrogate string storage remain
unfinished. Fixed-width input normalization follows the chosen integer mode.

Explicit-base `int(text, base)` and `int(text, base=...)` calls have direct
lowering for builtin strings, bytes and bytearray, including saved aliases, class fields
and multi-source `map` callbacks. Bases 0 and 2 through 36 support signs,
prefixes and underscores; invalid bases and literals retain Python errors.
Fixed-width results wrap at the selected width. ASCII parsing scans bytes;
Unicode mode uses the pinned decimal-digit and whitespace tables. Custom base
`__index__` objects, external buffer storage and CPython conversion
digit limits remain unfinished.

Fixed-name imports now compile supported user modules, pure-Python packages and
bundled module sources to separate typed namespaces in the same Rust file.
Original AST, symbol-table, scope and source positions remain attached to each
source unit. Initialization runs once at the original import statement, with
partial namespace caching for circular imports. Module references, supported
attribute values and exported callables preserve identity and defining globals
through aliases, function arguments, returned values and captured defaults.
Relative imports and parent-package attributes use the same namespace objects.
The implementation does not load Python files at runtime. Arbitrary namespace
keys, import-spec objects, lazy annotation descriptors, runtime imports and
`--include-module` dynamic bundles still require implementation. Replacing
`sys.stdin`, `sys.stdout` or `sys.stderr` requires stored stream-object dispatch;
such assignments are rejected instead of silently continuing to use the native
standard streams.

Immediate `for`, reduction, `list`, `set`, `sorted`, `next`, unpacking, and string
`join` consumers use the same normalized producer plans. Core builtin aliases
are resolved from definite lexical bindings; a spelling alone does not prove
builtin identity. An alias absent on a branch or loop edge is not treated as a
definitely bound callable. Splitting text or bytes uses a common source adapter,
and proved integer projections share a parser for `map`, generators, and eager
comprehensions. Lazy unpacking converts exactly the first excess item before
raising a cardinality error, while eager comprehensions finish before unpacking.
Producer conversion errors and consumer cardinality errors retain their own
source frames. Exact builtin list/tuple unpacking reports the complete sequence
length in Python 3.14's excess-value error. Lazy producers inspect only the
first excess item and retain the error without a full-length claim.
Unpack adapters are replaced on each original target analysis. If a producer
widens from an uninhabited element to a fixed tuple, lowering uses that current
positional tuple layout and does not retain the earlier empty cursor. Genuine
uninhabited producers keep their checked empty path.
General dynamic callable values and conflicting core-name
rebinding still require direct implementation.
Dynamic builtin-list row unpacking is selected from reached allocation facts before
Rust lowering. Input-built rows support assignment, `for` and comprehension
unpacking, including `enumerate` nesting. The native iterator adapter checks each
level before its target stores, reports exact list cardinality errors and retains
shared row mutations and ordered partial effects in nested targets.


`set(iterable)` and set comprehensions consume the same typed streams in every
integer mode. Exact-set sorting with `key=None` permits traversal whose order
cannot affect the result; this permission crosses a transparent `iter` adapter,
but does not cross callbacks, generators, `enumerate`, or `zip`.
Container name lookups, including unbound-name checks, occur before later call
arguments. Their Rust borrows begin after those arguments, so mutations such as
`sum(values, values.pop())` retain Python's evaluation order. The same rule
applies to borrowed list arguments of native functions. Callbacks that replace
bindings through unsupported namespace writes remain rejected.

Positional `min` and `max` calls consume canonical call plans in every integer
mode. Supported values include integers/bools, strings, bytes, and immutable
tuples with supported comparable fields; fixed-width modes also support scalar
floats. Every argument runs before comparisons, ties retain the first value,
and tuples compare lexicographically with short-circuited field comparisons.
`key=None` is supported. Captured builtin identities can replace `min`/`max`
bindings without dispatching by their old spelling. Typed frames also support
`key` callbacks and the single-iterable `default` argument. Keys run once per
candidate in source order; equal keys retain the first original candidate and
mutable aliases are preserved. Empty input returns its captured default without
calling the key. Generator inputs use direct loop sinks, keeping construction,
keyword evaluation and body execution in their original order. Source callbacks
invalidate loop field caches through a shared semantic-effect registry. Bare
binary64 comparisons retain native partial ordering in every integer mode.
Direct mixed integer/float comparisons are exact in every integer mode;
identity-sensitive floating containers still require their own protocols.

Canonical builtin and registered native-member references have stable display
metadata, including builtin class names. Display of source functions and bound
methods still requires their name/address object protocol. Default user objects
raise ordering `TypeError` only when a comparison is actually needed; defining
custom special methods remains an explicit unsupported class protocol.

Native scalar constraints follow selected values through nested allocation,
tuple and iterator paths before requesting complete containing layouts. Cyclic
scalar dataflow can retain a proved scalar anchor without becoming a recursive
heap type. Structural lower-bound types remain part of inference; physical
alias provenance continues to contain actual allocation identities. Opaque
computed owner paths retain their selected-value projection for type fallback,
rather than being mistaken for empty cyclic equations. Unknown
producers and genuinely recursive heap layouts remain explicit capability gaps.

Generator expressions consumed by `sum`, `any`, `all`, `min`, or `max` lower to
typed Rust loops, including proved nested clauses, filters, and
`map`/`filter`/`enumerate`/`zip` adapters. Construction and iteration keep their
different evaluation times, and short-circuit consumers stop without evaluating
later elements. On typed frames, `list` and `next` also consume nonescaping
generator expressions. Positional `*generator` arguments fill the call's typed
argument buffer directly, including nested clauses and filters, without an
intermediate list. The first iterator is constructed at generator creation;
body evaluation follows the consumer's actual timing. Body `StopIteration`
becomes `RuntimeError`; a `map`/`filter` callback `StopIteration` ends one pull
without permanently exhausting a resumable source. Retained generator expressions
with synchronous `for` clauses compile from their original AST/symbol-table
scope into owned typed iterator frames. They support filters, target unpacking,
live module/free cells, yielded native cursor handles, independent instances,
shared exhaustion and `close()`. Their first iterator is obtained at creation;
filters and elements run only when pulled. Inner iterators are acquired anew
after each admitted parent item; their actual shared cursor handles and target
bindings stay in the typed frame across suspension. Statically compiled Rust
helpers use ordinary nested pull loops, with no operation interpreter. Suspended
environment and cursor ownership is checked, including every inner provider and
the actual handles returned by source `__iter__`. Additional traced roots for
collected class instances are not implemented for these nested fields and remain
a named boundary. Admission distinguishes each proved standard-module
consumer's iterable positions from payload, count, initial, key and other
arguments. Unknown or rebound callable identities retain the deferred path;
being a standard-module member alone does not prove eager consumption. For a
retained expression allocated once by a module-body assignment, a proved
bounded call cycle can reach that same cursor again. `next()` raises
`ValueError` while the cursor is running, and a handler inside the callback can
continue the outer pull.
Class-namespace creation, async clauses, nested-clause walrus effects,
`send`/`throw`, cyclic captures and recursive/asynchronous resume callbacks retain
specific positioned diagnostics. Floating-point compensated
`sum` is not implemented here.
Ordinary `for` loops share these typed adapters, including string character
iteration, `reversed`, destructuring `enumerate`/`zip`, and generator producers.
They preserve `break`, `continue`, `return`, and loop `else`. A possibly unset
scalar target uses `Option<T>` with a positioned Python unbound-name error on
read, including zero-iteration and filtered-generator paths.

Fixed-shape list literals can retain per-position types for constant
indexing, record unpacking and iteration over records. Their physical element
carrier remains a typed finite union, so aliases and mutable list identity are
preserved. Unknown allocation origins, resizing, reordering and unproved
callback effects conservatively widen positional facts to ordinary list facts.

All integer modes support uniquely owned flat integer lists, indexed reads and
updates, copied lists, ordinary list operations, `sorted` with supported immutable key results,
and slicing with positive or negative steps. Slices make independent lists.
Nested lists with proved integer/boolean, text/bytes, None, or recursively
immutable tuple payloads use typed shared handles in every integer mode. Named
row aliases, shallow `copy`, repetition/concatenation, item mutation, ordinary
function parameters/results, live list iteration, and printing retain object
identity. Captured row handles survive replacement or clearing of the parent.
Shared-list indexing through stable local names and scalar, non-reentrant
indices borrows the existing handles directly. Nested paths retain parent
borrow guards instead of acquiring a new reference-counted handle for each row.
Scalar stores and scalar augmented assignments use the same path when its
evaluation-order and storage-effect proofs apply. Effectful indices retain
owned handles and short borrows so mutations still observe Python semantics.
List `for` loops can retain one immutable contents borrow when solved allocation
and call-effect facts prove that the body cannot mutate any possible source
object. Mutations of other proved disjoint lists remain allowed. Cached source
function effects retain their actual receiver origins; delayed or unknown calls
prevent the optimization. Repeated executions of one allocation site are never
assumed to identify distinct objects. Direct list loops and one-source `iter`
and `enumerate` adapters share this proof. Eager adapter arguments finish before
the borrow starts, and the captured owner and borrow leave scope before loop
`else`, subsequent statements, or a function return. Other cases keep native
live cursors so alias mutation and suspended producer effects remain observable.
Source-function summaries refresh when their global binding dependencies change,
including a formerly absent builtin override. Content-type epochs created by
`clear()` keep their original object identity for alias proofs. Reference-field
proofs include updates made through every such epoch, including caller-owned
containers cleared and refilled inside another function. Symbolic writes to
reference fields reach a finite weak-update fixed point separately from type
layouts; protocol preconditions are checked again against those final fields.
Builtin method reference results and stored iterators preserve symbolic input
paths, and function-summary cache keys retain argument paths as well as origins.
Iterator rewrapping keeps finite root sets rather than growing nested histories.
Unmodeled calls or implicit protocols conservatively invalidate heap-alias
proofs across the program, including before a loop or through reentry into an
earlier function. Canonical standard input and closed primitive mappers retain
their sealed non-reentrant paths; delayed producers with unproved effects do
not retain loop borrows.
Subscript receivers and indices execute once; assignment evaluates its RHS first,
and numeric item augmented assignment reads the old item before its RHS and checks
the stored index again after a length-changing RHS. Shared-list `+=` and `*=` retain that same list object, including self-extension,
zero/negative repetition and shallow nested row handles. Both name and indexed
list targets capture their original reference before evaluating the RHS. Standalone flat arrays retain owned-vector storage when their unique ownership
is proved. Shared name aliases, returned argument references and caller-owned
list mutation through ordinary functions select the same typed handle storage. Shared nested-list slicing, element-layout changes
through `clear`, float/custom element identity, and recursive object graphs remain
explicit unsupported operations. In all integer modes, strings default to ASCII:
lengths, indices, slices, and `count` bounds use bytes without per-access ASCII
detection. `--string-mode unicode` selects Python code-point semantics. The
source-comment directive overrides CLI/API settings. Non-ASCII strings require
Unicode mode; ASCII mode does not detect and switch automatically.
ASCII selection also applies to numeric-text parsing and buffered text input.
Text input rejects non-ASCII bytes, while binary streams retain arbitrary bytes.
Unicode mode is required for non-ASCII digits and whitespace. ASCII output
omits Unicode property tables and code-point cache implementations.
Unicode mode selects semantics, rather than including every Unicode table.
Only operations that need bundled Unicode data retain it and its notice,
including with `--no-optimize`. Integer-only classes, recursion and BigInt
literals do not require those tables. Numeric text conversion can require
Unicode digit and whitespace data even when the result is an integer.
Integer conversion from bytes always uses ASCII numeric rules and does not
require Unicode tables, regardless of the selected string profile.

Uniquely owned flat lists of supported immutable values share direct
`index`, `count`, and `pop` lowering. Search bounds use Python slice-style
normalization, numeric bool/int equality is preserved, and arguments finish
before the receiver's current contents are searched or mutated. Pop checks
index-size overflow and keeps unbound-name errors distinct from empty-list
errors. Element comparisons that require unsupported identity or object
protocols, including floating-point element identity, remain `E006`.

Concatenation and repetition of proved flat lists share one operation plan in
fixed-width and BigInt modes, including immutable bool/string/tuple elements.
Operands are evaluated in source order; results have independent list storage.
Repetition counts use checked index-sized conversion even for empty lists, and
allocation sizes use checked structural arithmetic.

String methods include `strip`/`lstrip`/`rstrip` with an optional
character set, `count` with bounds in the selected string model, and `join` over a proved
string iterable. Joining exhausts generator inputs before constructing its
result. Unicode whitespace includes Python's additional U+001C–U+001F range.
All integer modes use the immutable `NativeText` interface in scalar
bindings, function signatures, classes, and containers, with storage selected
for the configured string model. Cloning a string shares
its storage, and literal sites retain static storage. Unicode lengths are
cached; indexed reads lazily build and reuse code-point offsets. ASCII reads
retain byte-based borrowed views and carry no Unicode cache fields.
Mutable formatting and output builders remain
ordinary Rust `String` values. String identity and the remaining general object
protocols still need direct implementation.

Builtin `str` predicates support `isupper`, `islower`, `isalpha`, `isalnum`,
`isascii`, `isdecimal`, `isdigit`, `isnumeric`, `isspace`, `istitle`, and
`isidentifier`. Builtin `bytes` supports its corresponding ASCII predicates
(`isupper`, `islower`, `isalpha`, `isalnum`, `isascii`, `isdigit`, `isspace`, and
`istitle`). Bound methods retain their original receiver and the class
descriptors can be called with an explicit receiver. Extra arguments or
unsupported keywords raise `TypeError` after argument evaluation.
The ASCII string profile uses direct byte classification; opt-in Unicode uses
pinned CPython Unicode 16.0 properties, including titlecase and identifier data.
Byte whitespace retains its distinct ASCII rules. Single-codepoint projections
can be classified without creating a string. Whole `isascii` reads cached
immutable-owner metadata: the default profile assumes ASCII, while Unicode mode
verifies the classification once. Generated output includes only the selected
predicates/property tables and retains their Unicode notice after pruning.
Class overrides remain ordinary user methods; builtin string subclasses and
remaining class protocol integration are still required work.

Structural type descriptors are shared by binding joins, declarations,
function signatures, and tuple operations. Fixed tuples of immutable scalar
values use ordinary Rust tuples and support aliases, unpacking, indexing,
comparisons, Python-style printing, and typed function arguments/results.
Tuple allocation materializes borrowed immutable fields before constructing the
Rust tuple, so the same finite-union or non-Copy tuple operand may appear more
than once. Owned temporaries move directly, and proved Copy fields retain plain
copies; cloning a containing tuple is not used to repair an earlier field move.
Possibly unbound tuple bindings use `Option<TupleType>` storage. Homogeneous variable-length tuples use immutable shared handles, including
`tuple(map(int, input().split()))`; their length is checked when unpacked rather
than inferred from later target counts. Indexing, iteration, printing, supported
comparisons and immutable keys share the same element types as fixed tuples.
Mutable tuple elements and unproved comparison protocols still require lowering.

Truth-only expressions in `if`, `while`, `not`, `bool`, conditional tests and
supported comprehension filters use short-circuit Rust boolean operations.
Lists and other supported containers can participate without constructing a
mutable list/scalar value union. Receiver effects and skipped operands retain
their source order, and loop-exit facts remain conservative after mutations.
Value-returning `and`/`or` and conditional expressions use typed result carriers.
An owned container can move into its selected result; a proved shared list keeps
the same reference through nullable values, finite alternatives, function
returns and control-flow joins. Different shared element layouts retain separate
typed alternatives rather than copying or widening an existing object. Borrowed
mutable dictionaries and sets still need shared storage before they can use
these result paths. Custom class truth protocols remain unfinished.

Non-escaping lambdas support immediate calls and `sort`/`sorted` key callbacks.
Definition-time immutable defaults run once, parameters retain their own lexical
scope, and free bindings are read at invocation. Keys are computed once per item
before stable sorting, including with `reverse=True`. Mutable arguments/defaults
on this eager path, variadic packing and callbacks observing the list currently
being sorted remain unfinished and produce a specific diagnostic.

Proved finite value alternatives share canonical types across ordinary binding
joins, function arguments/results, and immutable container fields. Each shape
uses its own typed Rust enum; nullable values use `Option<T>`. An unbound name
has a separate outer binding state, so bound `None`, an empty tuple, and an
unbound name remain distinct. Joined return types come from typed return records,
including a reachable implicit `None` return. Truth, Python-style output, equality,
and identity checks against `None` dispatch over the actual alternatives.
Uniquely owned mutable alternatives can move across proved branches and returns;
creating shared mutable aliases still requires implementation. Arithmetic on
general finite alternatives, ordering on mutable alternatives, and the class
adapter to this representation remain unfinished.

Ordering of proved immutable alternatives uses a common comparison lowering in
all integer modes: integers/bools, `None`, strings, bytes, and supported tuples
dispatch to native operations or a positioned Python `TypeError` for the actual
incompatible pair. Operands are captured once; chained comparisons evaluate the
next operand only if the preceding relation succeeds. Tuple comparisons retain
lexicographic short-circuiting and the original error operator. All integer modes
share exact scalar integer/float equality and ordering, including finite numeric
alternatives, signed zero, infinities, and unordered NaN. BigInt comparisons
inspect integer limbs and binary64 significands without rounding the integer
or allocating a temporary integer. Floating tuple identity, mutable alternatives,
and general custom comparison protocols remain unfinished.

Ordinary comparison frontends consume one common set of captured operand
values before dispatching to finite, tuple, bytes, numeric, or keyed membership
operations. Nullable bytes equality therefore compares the actual payload, and
mutating operands cannot be emitted again while selecting another frontend.
The first two comparison operands always run; each later operand runs only when
the previous relation succeeds. Boolean operators and conditional expressions
also join mutation facts across paths that may be skipped. Pure allocation
analysis forks and joins those same conditional effects, including clear epochs;
accepted builtin list/deque/set/dict clear expressions return `None` without
leaving stale container cardinality proofs. Mutable equality, non-`None` object
identity, general operations on nullable values, and remaining class integration
are still unfinished.

`collections.deque` values use one native `VecDeque<T>` storage adapter in i64,
i128, and BigInt modes. The element representation is solved from ordinary
producers and mutations, including integers, booleans, text, bytes, None,
immutable finite alternatives, and fixed or homogeneous tuples. Trusted imports, module members, aliases,
and function-local imports resolve through the same callable identities. The
constructor accepts supported typed iterable producers and optional `maxlen`, including
proved nullable bounds. Append/pop operations at both ends, extend/extendleft,
clear, copy, count, index, insert, remove, reverse, rotate, readonly maxlen,
integer-indexed item reads/writes/deletion, content comparisons, membership, printing,
and existing stream consumers share typed native lowering. Bounded queues evict
from the opposite end; a zero bound still consumes source iterator effects.
Exact self-extension snapshots the original contents, while copy produces an
independent deque with the same bound. Plain print arguments retain mutable
identity until later arguments finish; starred arguments capture their expanded
values at their own evaluation point.

Ordinary unique-owner programs keep their direct deque path. Typed frames also
store shared deque handles across function arguments/results, object fields and
aliases. This frame adapter supports constructor iterables and nullable maxlen,
append/appendleft, pop/popleft, clear, shallow copy, len/bool, readonly maxlen,
identity, integer-indexed reads/writes/deletion and display. Indexed augmented
assignment loads before the RHS and retains the captured owner/raw index for
the store, including a length change or global rebinding during the RHS. Bounds
and index conversion errors retain their Python ordering. Shallow copies preserve
mutable child handles. Later argument effects cannot replace the already captured receiver. Zero maxlen still
consumes constructor source effects, and invalid bounds are checked before pulling
the source. Live forward frame cursors retain their deque owner and check structural version
stamps, including after exhaustion. Indexed replacement remains visible without
invalidation. List/tuple/reduction/extrema/sort consumers, map/filter/zip, normal
loops and comprehensions share this pull protocol, including finite source unions.
Extend/extendleft snapshot only an actual self-extension, identified by native
object identity. Iterator/generator arguments remain live, with partial effects
before a mutation error. At maxlen=0 extension consumes the source without
changing iterator state, while append still invalidates existing cursors.
Reversed cursors, custom index conversion, stored builtin method aliases, search/ordering protocols,
deque subclasses and arithmetic remain separate requirements. Floating/custom
search protocols and general aliases outside this admitted frame slice still
need their respective adapters. Shared deque ownership uses the same acyclic
lifetime proof as native closures and mappings. Unsupported cases remain positioned diagnostics; no VM or
implicit Python execution supplies these operations.

Proved immutable tuple keys use structurally typed Rust sets and dictionaries
in every integer mode. Numeric keys preserve Python's bool/int equality while
retaining the original key, and dictionaries retain insertion order. BigInt
integer keys use the same typed containers. The frame adapter also stores
shared dictionaries and sets in typed reference-counted handles, including
mutable dictionary values, class fields, captured arguments and returned
aliases. Dictionary/set literals, comprehensions and constructors preserve
source evaluation order. Frame keys may be integer/bool/float, text, bytes, `None`,
or compatible immutable tuple shapes. Finite numeric alternatives and unions of
compatible tuple layouts share a separate canonical key ABI while retaining the
original source key objects. Custom hash/equality and incompatible heterogeneous
key families remain unfinished.

Frame dictionary indexing, assignment, numeric augmented entries, membership,
`get`, `setdefault`, and shallow `copy` preserve shared payload identity. They
retain the original key on equal-key overwrites. Set membership, `add`, `copy`,
length, truth and `sorted(..., key=None)` use the same typed key adapter.
Canonical builtin `set.update(*iterables)` and `set.clear()` preserve the shared
owner and return `None`. Calls capture the receiver and evaluate/expand every
argument before mutation; update then consumes sources sequentially, retaining
earlier insertions when a later source or unhashable element raises. Existing
typed iterable adapters supply list, tuple, range, text/bytes, dictionary/view,
iterator and admitted source-generator sources without holding a destination
borrow across callbacks. Actual builtin set sources use a separate callback-free
contents operation over immutable builtin keys, with self-update as a no-op;
this does not expose or certify their internal traversal order. Clear empties
the existing owner, including aliases. Explicit keywords and invalid clear
arity raise after their argument effects, and positional `*` expansion retains
Python's sole-star versus multiple-segment evaluation schedule. Stored/unbound
set mutation method values, custom hash protocols and unsupported
iterator payload lifetimes retain positioned capability diagnostics. Numeric
set contents operations preserve shared versus distinct NaN key identity.
Float-bearing set traversal/display/pop requires a proof that every contributing
key producer excludes NaN: currently original numeric/tuple literals, immediate
literal-sequence constructors, registered literal mutations and closed copies.
Unknown aliases and callback producers retain positioned diagnostics. This does
not invent a seeded order for CPython's object-pointer NaN hashes. Frame dictionaries provide live `keys`, `items` and `values` views, preserving
captured owner identity, insertion order, current values and mutable payload
aliases. Dictionary/view cursors check size changes at each pull, release all
borrows before callbacks, and stay exhausted after completion. Traversal uses
linked storage with O(1) cursor progress, without eager key snapshots or
repeated scans. Frame deletion/mapping expansion, view membership/set-like
operations, recursive ownership cycles and arbitrary mapping subclasses still
need their own protocols. The existing unique-owner path retains its
separate deletion support described below.

`collections.Counter` is a registered native mapping subclass with shared
handles. Canonical imports and saved constructor aliases preserve their class
identity; `isinstance(counter, Counter)` and `isinstance(counter, dict)` use the
registered class metadata. User modules named `collections` retain their own
exports and are never replaced by this adapter.

Native `collections.OrderedDict` uses shared linked slots for average constant
time `move_to_end` and `popitem(last=...)`, including retained methods. Typed
mappings and pair iterables are accepted. OrderedDict views, live
order-changing iteration, and comparison between two OrderedDicts remain
positioned native diagnostics.

Counter constructors accept typed iterables, dictionaries, other Counters,
`None`, and compatible named counts. Extra positional arguments raise the
constructor's `TypeError` after evaluating the supplied arguments. Missing
indexing returns zero without inserting a key; `get` keeps its ordinary
dictionary default behavior. Copy,
mutation, class fields and returned aliases retain the same count/key storage
rules. `update` and `subtract` accept supported iterable/mapping/optional sources
and keywords. Counts can be builtin integers, booleans, or floats. A missing
count remains the integer zero, and updates preserve the numeric type of the
result. Integral/boolean key equivalence retains the original key, including
during updates.

`most_common` preserves insertion-order ties. A requested finite positive limit
uses O(m log(min(n,m)+1)) counting/selection work and O(min(n,m)) auxiliary storage;
a nonpositive limit avoids traversal. Unbounded selection and Counter display
sort by count. A float limit of `1.0` selects one item; other float limits
raise the corresponding CPython `heapq.nlargest` binding error.
`total` shares the compensated floating sum with builtin `sum`. Integral
totals use the selected integer mode. Ordering mixed integer and float counts
keeps integer precision and preserves insertion order on ties. Ordering with
NaN counts has an explicit unsupported error. Live keys/items/values views use
the same checked dictionary cursors. Integral Counter arithmetic, set
operations, and comparisons retain their existing behavior. Fractional
operands for those operators remain positioned diagnostics. `elements()`
raises CPython's `TypeError` when it reaches a float count. Arbitrary count
objects and subclass protocols remain unfinished. Nonescaping generator
expressions have direct loop sinks for construction, `update` and `subtract`.

`collections.defaultdict` has canonical class identities, constructor aliases,
`isinstance` support and the dict base class. Factories can be `None`, builtin
callable identities such as `int`, `list` and `set`, and captured compiled
functions, lambdas or bound methods with compatible zero-argument calls.
Missing `d[key]` reads invoke the current factory once, release storage borrows
before calling it, then insert only if the factory did not already insert the
key. A reentrant insertion preserves the existing key/value, matching CPython
3.14. Existing reads, `get`, `setdefault`, membership and views do not call it.

`default_factory` is a mutable shared attribute; assignment need not be callable,
and a later missing read reports the resulting Python error. Constructors
accept an optional typed dictionary or iterable of two-element pairs and named
values. The `dict` and `defaultdict` constructors accept typed list and range
entries and validate each entry's length before inserting its key and value.
Nonescaping generator pairs use direct loops and preserve first-iterable
evaluation before later arguments. An excessive positional argument count
raises `TypeError` after the factory's callability check. Copies retain the
factory and mutable value aliases with independent mapping/factory fields. A live cursor owns the whole
mapping, including its captured factory. Missing factory calls invalidate loop
field caches through the same semantic callback effect registry as sorting and
extrema callbacks. Custom callable-object/class factory protocols, explicit
`__missing__` calls, factory deletion, subclassing and recursive ownership remain
positioned conversion diagnostics. Typed key-family restrictions still apply.
The separate deque adapter has not yet been connected to this linked frame
path, so programs combining these factories with canonical `collections.deque`
currently report a positioned missing-member conversion diagnostic.

On typed frames, builtin text and bytes `split`/`rsplit` bind `sep` and `maxsplit`
through the shared call signature. Captured receiver, positional arguments and
keywords retain Python evaluation order, including keyword order and later
receiver rebinding. `None` separators use Python whitespace rules, with distinct
bytes whitespace. Zero/negative/boolean limits, empty fields, overlapping
separators, right splitting and empty-separator errors are supported. Maximum
limits are checked against the target signed index width after selected integer
normalization. The original source error location, exception type and full final
message are retained for supported binding/argument failures.

Word cursors borrow their source and produce the final typed list directly;
right splitting reverses the collected vector once. ASCII whitespace paths use
byte cursors without repeated ASCII detection; Unicode whitespace paths scan
valid character boundaries. Finite text/bytes receiver and optional separator
alternatives use the same native kernels. Saved builtin bound methods, custom
`__index__`, bytes-buffer protocols and arbitrary string subclasses still need
separate adapters. Canonical text-method selection also resolves symbolic
container/tuple field receivers from their exact solved source-expression facts,
without replacing or rewriting the original allocation path.

Frame `str`/`bytes` `strip`, `lstrip` and `rstrip` bind one optional positional
`chars` argument. `None` selects the type's whitespace rules; other builtin
text/bytes arguments are character sets, with empty sets preserving content.
Receivers are captured before argument callbacks, including field rebinding.
Finite builtin receiver/character alternatives retain their concrete native
return types. The existing text kernel supports ASCII and Unicode; bytes use a
separate slice kernel and whitespace set. Wrong closed argument types, extra
arguments and forbidden keywords retain Python error messages and source
frames. Plain text calls that the static path already supports stay there; bytes
and optional/error bindings use semantic frame capability selection. Saved
builtin bound methods, custom bytes-buffer objects and arbitrary string
subclasses still require separate protocols.

Frame `str.replace`/`bytes.replace` use captured receiver, old/new and count
values with shared call binding. Both support empty/nonoverlapping patterns,
zero/negative/boolean counts and checked signed index-width limits after selected
integer normalization. Text count may be a keyword; bytes arguments remain
positional. Binding, old/new type checks and count conversion retain Python
validation order, source frames and full final error messages. Unicode empty
text patterns insert at code-point boundaries; bytes retain arbitrary values.

Text uses standard native pattern matching. Bytes build a prefix table once,
scan in O(n+m) work per pass and store no match-position list. Output lengths
use checked structural arithmetic and fallible capacity reservation before
copying. Finite builtin receiver/argument alternatives use the same typed
kernels. Saved builtin method values, custom bytes-buffer/`__index__` objects
and arbitrary builtin text subclasses still need their own protocols.

Frame text/bytes `find`, `rfind`, `index` and `rindex` bind one required pattern
and optional positional start/end values. Bounds accept builtin integers,
booleans and `None`, clip large/negative values after selected-width arithmetic,
and preserve empty-pattern/out-of-range behavior. Bytes also accept integer
needles from 0 through 255. Text validates its pattern before bounds; bytes
validate bounds before their integer/buffer pattern. Missing raising searches,
wrong closed arguments and invalid bindings retain Python error text and frames.

Text reuses cached native windows and standard string matching. Unicode byte
results map to code-point indices by binary search through cached boundaries;
ASCII avoids Unicode scans. Bytes reuse the forward prefix matcher and use a
reverse prefix scan for rightmost matches, including overlaps, without copying
or reversing input. Single-byte and empty-pattern cases have direct paths.
Native user methods named find/index remain ordinary source calls. Custom
`__index__`/buffer objects, saved builtin methods and arbitrary text subclasses
still require their own protocols.

Frame `str.count` and `bytes.count` share the search binding and clipped-bound
protocol, with nonoverlapping matches and Python empty-pattern behavior. Text
counts use the selected character model; bytes accept integer needles from 0
through 255. Text validates its pattern before bounds, while bytes validate
bounds first. Shared byte-pattern cursors scan without a match-position list.
Canonical simple text calls retain the existing static adapter; bytes, nullable
bounds and argument errors select typed frames. User methods named `count`
retain their source identity. Custom `__index__` and buffer objects remain
positioned unsupported protocol diagnostics.

Direct frame `for` loops admit builtin `str` and `bytes` through the shared
source/pull registry, including text/bytes or text/list/range alternatives,
`enumerate`, nested loops, zero iterations, break/continue and retained owners
when source names or fields are rebound. Text yields configured characters;
byte sources yield integers. The existing inline one-character text carrier
avoids a heap allocation for each yielded character. This capability does not
force otherwise static text loops onto frames.

Frame `str`/`bytes` `startswith` and `endswith` use cached native windows and
borrowed prefix/suffix comparisons. They support positional int/bool/None
start/end bounds, selected-width clipping, empty patterns/windows, finite
receiver alternatives, and fixed or runtime tuples of candidate patterns.
Bounds are validated before patterns. Tuple members are checked in order and
matching stops on the first success, so a later invalid member raises only
when reached. Integer byte needles are rejected for these methods. Original
receiver and argument evaluation order and exact tested Python binding/type
errors are retained. Saved search methods and builtin text descriptors use
these same kernels. Custom index and buffer objects remain separate protocols.

`tuple(iterable)` shares the typed source/pull adapter on frames. It materializes
immutable tuples with alias-preserving mutable elements, retains an existing
tuple's identity, and shares the empty tuple. Fixed and runtime tuple query
keys are converted to the stored canonical hash representation in O(key size),
including nested tuple lengths. This retains hash lookup complexity and avoids
scanning dictionary entries. Real numeric key equality is exact beyond binary64's
integer precision. Equal int/bool/float keys share the rational numeric hash,
including signed zero and infinities; an overwrite retains the original key.
The selected integer policy applies to integer values, never to float keys.
Queries into an existing integral key ABI use checked exact representability;
an out-of-range or fractional float is absent rather than wrapping. Dictionaries
retain distinct NaN keys and recognize aliases using the typed float carrier.
These rules follow [Python numeric hashing](https://docs.python.org/3.14/library/stdtypes.html#hashing-of-numeric-types)
and the [CPython 3.14.4 hash implementation](https://github.com/python/cpython/blob/v3.14.4/Python/pyhash.c).
Custom and complex-key protocols remain precise conversion diagnostics.

Immediately consumed typed iterators retain the actual ownership of each projected
field. Copy payloads stay direct Rust values; borrowed immutable tuples, bytes,
BigInts and stable shared handles are cloned when an owned item is required.
Shared mutable payloads retain their aliases. The existing borrowed integer-row
protocol and owning iterator moves are preserved.

Builtin dictionaries support `del d[key]`, including sequential deletion
targets, checked missing-key errors and numeric augmented entry updates.
Receiver lookup and key evaluation run once; augmented assignment fetches the
old value before its right operand and stores after that operand's effects.
Deletion/reinsertion preserves Python insertion order and the original key on
an overwrite. Admitted keys include immutable real numeric, text, bytes, `None` and
compatible tuple shapes; general object/complex hash protocols remain unfinished.

Numeric augmented entries reuse one existing hash slot when the right operand
is proved scalar and cannot call Python code or access container storage. The
same scalar effect proof serves class-owned list updates. Missing-key checks
still precede right-operand errors, and a failed calculation does not commit a
value. Effectful right operands keep the separate lookup/evaluate/store order.

Programs with proved key deletion use hash indices and reusable linked slots:
lookup, insertion and deletion take expected amortized O(1), traversal is O(n)
in the live entry count, and slot storage grows with peak live occupancy.
Function specializations propagate this storage requirement to their caller.
Programs without deletion retain dense entry storage. Index and entry reserves
are checked. Mutation during active dictionary iteration, shared mutable
mapping arguments/aliases and custom `__delitem__` protocols still require
their corresponding direct storage/protocol adapters.

A shared semantic constraint graph supplies ordinary function allocation shapes
and loop-header binding types to the fixed-width and BigInt emitters. Empty
list/set/dict fields start as type variables; proven insertions, indexing,
iteration, copies, and function results constrain them before Rust generation.
Branch joins and loop back edges, including continue paths, reach a fixed point;
break-only values join at the exit. Unconstrained empty fields use an uninhabited
Rust type, rather than guessing an integer element. Cleared uniquely owned
containers receive a separate content epoch, preserving the former shape of
existing copies. Maybe-unbound carriers remain distinct from a bound `None`.
The solver never emits or executes source expressions. Edge transfers preserve
zero-iteration values and move mutable payloads once. Mutable shape-changing
loop exits without a proven shared carrier, recursive mutable object graphs,
and the class allocation/field adapter still require implementation and produce
`E006`; no alternate execution backend is selected.

Symbolic container fields preserve their allocation provenance through nested
indexing, tuple projections, iteration, and ordinary function parameters.
Mutating a selected row therefore constrains that row's elements. All three
integer modes support adjacency-list construction from initially empty rows,
including the unchanged `examples/bfs.py`. Semantic shape constraints are separate
from allocation identities: they select physical shared storage without inventing
objects or assigning an arbitrary integer payload to unconstrained rows. Shared
sequence cardinality remains unknown so mutation through aliases cannot leave a
stale empty/nonempty proof. Sorting callbacks that observe the shared target via
an alias or parent remain rejected until temporary-empty sorting visibility is
implemented. This guard conservatively rejects observing another shared-list
binding in the enclosing scope as well; scalar parameters with the same spelling
keep their lexical owner.

Stable, definitely bound string owners can be borrowed once at a loop or
generator entry. Indexed characters carry a code-point projection for direct
comparison, while escaping characters retain the configured string semantics.
The proof excludes owner rebinding and unknown attribute/callback effects and
preserves the indexed read's checks and evaluation order. In fixed-width ASCII
mode, proved unit-stride affine reads can use guarded byte spans and ordinary
Rust iterator loops. Guards use captured range arguments, actual owner lengths,
and checked arithmetic for every intermediate index expression. If a guard does
not hold, the original checked Rust loop preserves Python error and side-effect
order. This does not select an interpreter or a different execution backend.
BigInt and Unicode reads retain their selected checked operations.

Immutable string/tuple list elements share `ListType(element)` metadata with
literal, comprehension, stream materialization, indexing, append, copies,
slices, and Python-style output. Proved owned list results can cross function
boundaries. Typed sorting is stable and computes a supported key once per
element. `next` immediately consumes a typed iterator with construction/default
evaluation before its first pull and a positioned `StopIteration` on exhaustion.
Nullable `next` defaults retain the distinction between exhaustion and a yielded
`None`. Escaping iterators, unproved aliases and remaining sequence
methods are still required work. Producer/consumer normalization is being
unified further; these operations do not establish full Python compatibility.

`os.read(0, n)` performs one read of at most `n` bytes from standard input and
returns what that read obtained. On Unix it reads beneath the input buffer,
leaving prefetched bytes available to subsequent buffered or text operations.
`os.write(1, data)` and `os.write(2, data)`
write immediately and return the length. As with CPython writing to a pipe or
file, buffered print output can follow raw bytes written earlier. Other
descriptors and other `os` members report `E006`. Assigning `None` to
`sys.stdin` or `sys.stdout` is accepted when no code uses `print`, `input` or a
standard stream object, where the replacement is unobservable.

Canonical `atexit.register`, `unregister`, `_clear` and `_ncallbacks` compile to typed
normal-termination callbacks. Registration captures the callable and arguments
once and returns that same callable; shutdown invokes a snapshot in LIFO order
after normal return, `SystemExit` or an unhandled main exception. Uncaught `sys.exit` with
a typed source instance calls its display method after pending cleanup.
Suppressed exits leave that display unused. Main errors are
reported first. Callback failures are reported and do not stop later callbacks
or replace the main exit status. Registration, clearing and removal during
shutdown preserve the original snapshot. Newly registered callbacks are
cleared after the snapshot finishes. `unregister` removes every equal
callback from the live registry. Source functions and closures use their
retained identity, and ordinary bound methods compare the original
function and receiver.
Callbacks use live module bindings and retain supported owned arguments,
defaults, lexical cells and bound receivers. The immutable NativeComplex leaf
is retained by value and has no callbacks or outgoing GC edges. Unknown retained providers, cyclic
class/closure payloads, custom callable objects, classmethod/custom-receiver
error representations, user equality callbacks during removal, and `_run_exitfuncs`
remain positioned diagnostics. Function-address observations outside shutdown
remain unsupported; unraisable function headers use real snapshot-local identity
witnesses, preserving alias relationships without extending callable lifetimes.
The script-file entry boundary flushes canonical stdout before reporting a
main exception or exit payload, then runs callbacks. New callback output stays
buffered until an explicit flush or the final flush; callback error reporting
does not itself flush that text buffer.
This is a bounded native API slice, not complete interpreter shutdown support.

Direct proved-str `encode()` calls produce UTF-8 bytes in both string modes.
Default and literal UTF-8 codec aliases support positional/keyword binding,
argument effects, empty/NUL/non-ASCII text and the builtin binding/type errors.
Typed string error-policy arguments retain NUL/type validation; valid native
UTF-8 text does not invoke an error handler, even when its name is unknown.
Dynamic/non-UTF8 codecs, stored/unbound encoder methods and lone-surrogate
strings remain positioned boundaries. Encoding retains no Unicode data table.

Canonical `sys.stdout.write(text)` writes to the shared buffered output and
returns the number of characters written. `sys.stdout.flush()` uses the same
output flush and exception path as `print(..., flush=True)`. Direct module
references, `from sys import stdout`, stream/method aliases, source-function
parameters, closures and registered callable consumers retain their original
canonical identity. Explicit and supported expanded arguments execute before
binding/type errors; writing a non-string never calls its `__str__`. Character
counts follow the configured ASCII or Unicode string mode. Replacing standard
streams, binary output buffers and additional stream attributes/protocols remain
positioned unsupported cases. Rebinding an imported module reference retains
its existing separate namespace-ownership boundary.

The generated program checks terminal status once when first needed. On a
terminal, a text write containing a carriage return or line feed flushes stdout,
including individual writes within `print`. Redirected stdout gains no
automatic flush on text writes.

Canonical `sys.argv` is a shared typed list in the actual builtin module
namespace. Its initial value is materialized on the first value access; importing
`sys`, calling unrelated APIs, or taking a branch that does not read `argv` never
inspects OS arguments. A successful source assignment replaces the module slot
before cancelling pending initialization. Saved references and `from sys import
argv` aliases retain the original list; in-place changes preserve shared element
and list identity. Canonical `getattr(sys, "argv"[, default])` uses the same
namespace slot and evaluates any default before lookup. The binding may later
hold a different native type.

The standalone launch contract uses the actual OS argument vector, including
its original `argv[0]`, empty arguments and invocation spelling. It does not replace
`argv[0]` with the compile-time source filename or a normalized executable path.
`__file__` keeps the existing source-filename metadata contract. A reusable typed
`OsString` provider supplies initial pure text data without retaining a scope or
control object; it does not depend on a custom C entry point.

Valid Unicode OS arguments are retained as ordinary text in both modes; ASCII
mode keeps its existing text-operation assumptions. Unix surrogateescape strings
and non-Unicode OS payloads need a wider string representation and remain an
explicit boundary at the first initial-value read, with the original bytes in
hexadecimal and no lossy conversion or panic. Overwriting `argv` before reading it
does not decode the unused initial payload. Native module attribute deletion and
unimplemented namespace observers remain positioned conversion diagnostics.

Closed source-prefix facts can refine a read to the actual initial allocation or
a completed dominating store. Runtime reads still load the current module slot,
and every real writer remains in its ABI. Opaque callbacks, reflection, suspended
finalization and ambiguous cross-function/module paths keep the summary union;
operations requiring a narrower receiver may remain unsupported on those paths.
The closed print-prefix proof depends on the existing rejection of source-defined
standard-output replacement and method overrides; custom output sinks need their
own effect capability before that proof can be extended.

Canonical `sys.set_int_max_str_digits` and `sys.get_int_max_str_digits` share
real native state across captured references and compiled functions. On this
API-selected path the initial limit is 4300, zero disables it, and nonzero
limits must be at least 640 and fit a signed C int. Arguments run before
binding/index/range errors; failed setters retain the previous value. The
setter accepts its `maxdigits` keyword. Builtin integer/boolean arguments and
closed builtin type errors are supported; user `__index__` callbacks remain
positioned unsupported protocols.

Decimal and other non-power-of-two input conversions validate syntax and count
digits, excluding separators/signs, before large integer construction. Leading
zeros count. Power-of-two bases remain exempt, and fixed-width normalization
still occurs after conversion. Original short fixed-width parsing loops are
retained; short tokens do not read the limit state. In BigInt mode, direct
str/repr/decimal formatting and pure builtin list/tuple/plain-dict displays use
fallible observers. Print preserves already written text when a later
conversion fails. Nondecimal integer presentation stays exempt.

This slice does not enforce the default digit limit in older paths that use
neither sys API: their previous unbounded conversion behavior is a remaining
compatibility gap. API-using BigInt container views, Counter/defaultdict/deque
displays and mixed custom-callback container displays require further fallible
observer support. Numeric deferred exception payloads (including mapping
KeyError and AssertionError messages) remain named boundaries where eager
rendering would change Python's exception type or timing. Existing unsupported
try/except routing is unchanged. No setter is discarded and no Display panic
stands in for a Python conversion error.

Fixed-width integer displays have at most 39 decimal digits and retain the
existing source-callback display path under every valid digit limit. Its live
list observers release element leases before invoking source repr methods;
borrowed finite-union receiver arms retain their actual shared object handle
for that invocation. Owned receivers and primitive display operands keep
their existing ownership path.

Trusted `sys.stdin`/`.buffer` imports and their `read`/`readline` aliases generate
direct reads through the same buffered input object. Ordinary entry functions
and function-local imports retain scope analysis. Text readers retain newlines
and return an empty string at EOF; binary readers return immutable `Vec<u8>`
values and use ASCII rules for integer splitting/parsing. Builtin `input()`
keeps its distinct EOF and newline behavior. Text input follows the selected
ASCII profile or opt-in strict UTF-8 Unicode profile. Custom/reconfigured
streams and surrogate escapes need further
direct implementation.

Immediate canonical `map(int, reader().split())` unpacking and list construction
reuse the input line buffer for zero-argument text and binary `readline` calls,
including proved reader aliases. Parsed integers are owned; no borrowed line or
word escapes the consumer. Stored maps, explicit split arguments, sized reads
and user callbacks retain their existing owned-input paths. Binary reads keep
raw bytes, and text reads retain their decoding and newline rules. Failed
parsing/unpacking leaves the next line available. Oversized scratch buffers are
released after consumption. `readline()` does not gain an implicit output
flush; builtin `input()` retains its existing flush and interactive behavior.

Typed source frames also call captured canonical `read`/`readline` values through
the same standard-input adapter, including calls inside map callbacks and
`from sys import stdin as stream` bindings. An optional positional size follows
the reader's integer/boolean/`None`, negative-size and overflow rules, with
validation before the first read or stream borrow. Reader keyword/invalid-arity
call errors and user-defined size `__index__` methods remain explicit
diagnostics. Native `bytes.decode()` and closed literal UTF-8 encoding names
produce text on this path; other encoding/error-handler protocols still require
their own adapters. A source using only `try`/`except` may still require an
unimplemented frame-selection route.

Builtin `print` also has its normal `None` result in assignment, nested call,
tuple and short-circuit expression contexts. These calls share the statement
printer's argument capture, formatting and explicit flush behavior. Replacing a
builtin with a function definition still requires callable binding versioning.

Fixed-width decimal `int(text)` and `int(bytes)` conversions use a shared
selected-width accumulator, including captured builtin aliases, lazy/eager word
streams and proved character projections. Signs, underscores, whitespace and
each integer mode's wrapping rules are preserved without an arbitrary-precision
temporary. Conversion-helper selection does not itself construct a standard-input reader. The
Unicode profile uses pinned Unicode 16.0 decimal and numeric-whitespace data;
retained data carries its Unicode notice. BigInt conversions keep exact parsing.


Static module and callable references support integer `math.gcd`, `lcm`,
`isqrt`, `factorial`, `comb`, and `perm`. Internal combinatorial arithmetic is
exact, and the returned result follows the selected integer mode.
Fixed-width results are computed with native integer operations without BigInt
temporaries. Combinations separate powers of two and use an odd modular inverse;
variadic LCM retains bounded factors so intermediate wrapping cannot corrupt
later gcd reductions. Mathematical argument expressions run before binding and
integer-index validation, preserving their effects and Python errors. These
six APIs also support captured references through linked module namespaces;
other mathematical object and function protocols still require direct lowering.

Float literals, variables, ordinary arguments/results, unary signs, truth and
display retain their binary64 representation in every integer mode. Typed
frames can also store and return these values. `int(float_value)` uses the
selected integer representation, including nonfinite conversion errors. General
BigInt/f64 arithmetic and identity-sensitive floating containers remain required
work.

Typed `isinstance` calls retain canonical primitive and container class
identities through aliases and captured arguments. Supported builtin classes
are `int`, `bool`, `float`, `str`, `list`, `tuple`, `dict`, `set`, `range`, `map`,
`zip`, `filter` and `enumerate`; checking an iterator's class does not execute
its callback. Boolean values match `int`. Class-info tuples short-circuit in
order, including invalid later members, and runtime variadic tuples use the
same protocol. A PEP 604 runtime union of supported builtin classes and
`None` also acts as class-info for `isinstance` and `issubclass`. These
unions preserve ordered `__args__`, equality, identity, display and their
`typing.Union` metatype. Source-class union operands, parameterized
generics and arbitrary union members retain positioned diagnostics.

Canonical one-argument `type(value)` returns finite builtin class objects for
represented scalar/container kinds, source and verified callable kinds, and
retained source-instance class references. Builtin classes preserve equality,
`is`, aliases, defaults, truth, `str`/`repr`, and `__name__`/`__qualname__`/`__module__`.
Returned classes invoke the existing constructor adapters; ordinary callbacks
and `defaultdict` factories use their real class callability and argument errors.
Stored builtin classes remain callable through class and instance attributes
without an implicit receiver.
Source-instance lookup reads its retained definition holder even after the
public class name is rebound. Returned builtin classes participate in local
`isinstance` guards; shared global subjects retain conservative facts.
Direct module-level constructor calls use the class at the call site. A
later assignment, including one made by an argument callback, does not
change the class retained by the call or by its result.
For top-level class-syntax `NamedTuple` declarations in the main module,
`type(value)` in the same module reads the original class definition even after
rebinding its name. Other NamedTuple declarations still require a per-value
class holder.
Three-argument dynamic class construction, unrepresented metatypes and class
attributes, builtin class addresses, and unsupported constructor protocols
remain positioned diagnostics. Further callback/rebinding contexts that lack
a proved source-class holder retain their specific holder diagnostic.
No Python function identity substitutes for a
returned class object.

Module bindings that shadow builtins preserve their actual values in ordinary
functions and source methods when original publication or all caller contexts
prove initialization without executable deletion or namespace reflection.
Rebinding keeps every actual callable producer and its defaults, closure,
receiver and defining module. Caller facts intersect and are recomputed when
bodies are revisited; unknown or potentially unbound contexts retain ordinary
builtin lookup. Argument effects precede body lookup while the original callee
is captured before its arguments.

Finite list, tuple and range alternatives use their registered native cursor
layouts in statement loops. An actual `None` alternative raises Python's
`TypeError` when iteration begins. Pending element cells remain unresolved
until the original producers reach a fair fixed point; no element type is
invented. Assertions retain their original truth test, conditional message
and failure order, and cursor capture preserves later name rebinding.

Statement loops over actual `None` or numeric scalars report Python's iteration
`TypeError` before executing the body or `else` suite. Source-generator frame
validation can use a complete solved local ABI for exclusively loop-bound
locals after checking every current concrete source and store. Earlier unknown
loop projections do not become retained payload types; real `None`, all stored
alternatives, unbound slots and ownership boundaries remain distinct. Opaque
iterator captures and genuinely unresolved producers retain strict diagnostics.

Typed frames dispatch finite list/scalar alternatives for list repetition and
concatenation, including nullable counts and Python operand errors. Supported
list `+=` and `*=` branches mutate the captured list handle; numeric branches
retain ordinary value arithmetic. Child layouts and mutable element identities
are shared with the original containers. Indexed reads dispatch list, fixed or
runtime tuple, text and bytes alternatives, preserving runtime index/type errors
and evaluation order. Sealed incompatible ordering alternatives produce Python
`TypeError` paths. These operations do not narrow globals or captured locals
across calls. Indexed writes through alternative owner layouts, unresolved
finite receiver alternatives, user index/subscription special methods and
remaining container protocols still require their native adapters.

Immutable range values can cross typed function returns, locals, closures and
object fields, including finite list/range alternatives. Their existing range
cursor remains independent for each iteration. `list(...)` materialization uses
the shared pull protocol for text/bytes and finite raw-source alternatives,
preserves saved iterator cursors, and raises Python `TypeError` for proved
noniterables. Direct list/range/tuple copy paths remain available and preserve
mutable element handles. Range object identity, display, checked `len(range)`
and escaped generator suspension still need their respective native adapters.

The ten `heapq` operations `heapify`, `heappush`, `heappop`, `heappushpop`,
`heapreplace`, and their `_max` counterparts operate directly on the original
typed list. Supported payloads include immutable integer/bool, text/bytes and
tuple values. Bare floats use Python's strict `<` comparison in every integer mode,
including NaNs. Shared list handles preserve caller/row aliases and capture
the receiver before later arguments run. Source-defined ordering and supported
builtin tuple/list keys use a typed fallible comparator path. Comparison and
truth callbacks run without active list borrows; C-accelerator comparison order,
current-slot reloads, partial updates, errors and heapify traversal are retained.
Fixed tuple keys may contain source instances and finite `None`/instance
alternatives, including nested fixed tuples. Element equality first honors
source instance identity, then runs the current source `__eq__` and its truth
protocol; only a differing field invokes `<`. Equal fields continue in Python
order. Reflected methods, `NotImplemented`, callback errors, same-length heap
replacement and earlier-field short circuits retain their effects. Comparison
phases validate the current canonical class slot before use; deleted,
unregistered or nonfunction slots retain positioned capability diagnostics.
An unvisited reflected slot is not loaded after an earlier method completes.
Comparison
plans register their actual reached instance-identity observers before immutable
instance layout selection, so an implicit tuple comparison cannot lose its
identity token. Ordinary arithmetic and tuple control remain native Rust.

Actual floating container comparisons and fixed-tuple heap keys select a typed
binary64 carrier with a checked identity token only for NaN values. Scalar NaN
equality remains false; tuple/list element equality first honors the identity of
a shared NaN. Aliases, captured defaults, closures, source fields and typed
iterator transport retain that token. `float(existing_float)` and unary `+`
retain the original value; supported arithmetic, unary `-`, `abs` and text/bytes
conversion create fresh NaN identities. Integer/float comparisons remain exact.
The unchanged reference `k_shortest_walk` driver is supported. Programs without
an actual float-container identity demand retain their existing `f64` path.

Integer-exponent `**` and canonical `pow(..., mod=None)` retain their original
sign-selected integer/float result ABI in identity-sensitive programs. A float
result receives a fresh NaN identity; a float input is unwrapped only for the
actual arithmetic. This covers integral/boolean and float bases, dynamic signs,
callable aliases/keywords and augmented targets. Checked BigInt conversion and
argument/effect order remain unchanged. Nonnegative integer literals retain
the direct integer path. This producer support does not prove any containing
set history non-NaN; finite modulus unions and floating-exponent identity
transport still require their separate native adapters.

Cached compiler-folded NaN constants still need source constant-object origin
tracking. Identity-sensitive programs retain positioned diagnostics for those
constants, floating math/packed-array producers, floating `sum`, floating-exponent power,
`round`, `divmod`, `format` and explicit float `is` observations until their
respective adapters preserve the complete producer/observer contract. Bare
mixed BigInt/float heap keys retain their existing capability boundaries.
No source function is replaced with a generic interpreter.

`sorted` and `list.sort` support registered real numeric and builtin list/tuple
keys with Python's strict less-than semantics, including NaN and exact mixed
integer/float comparisons. They use the existing CPython 3.14.4 stable index-sort
schedule; shared NaN objects inside tuples/lists retain identity-sensitive element
equality. Scalar-only float sorts keep unboxed `f64` values. Keys run once per
item, reverse ties remain stable, and callbacks retain temporary-empty list
visibility and original exceptions. A source set needs a proved non-NaN history
before sorting can observe its traversal; sorting is not an order-erasure proof
for NaNs. Nominal/custom floating-key protocols remain positioned diagnostics.
Nested mutable/runtime-length source-object containers,
cross-type reflected whole-tuple protocols, NamedTuple/source-object mixtures and `merge`
remain unfinished. Retained CPython-adapted
fallible helpers include their targeted attribution and license notice.

`heapq.nlargest` and `nsmallest` use the shared typed iterable and callback
adapters, including immediate generator expressions, saved cursors, class fields
and captured keys. Builtin floating scores, including nested list and tuple
keys, retain Python NaN comparisons and identity-aware decorated ordering.
Stable ties retain the original input order and object
identity. Count one skips the length shortcut and consumes live input. Otherwise
a count at least a known builtin length snapshots all elements before evaluating
keys. The bounded route retains O(k) entries, evaluates the first k keys before
heap construction, then interleaves each source pull with its key and a checked
heap update. Only retained entries are sorted at the end. Nonpositive counts
construct/validate iteration without pulling values; a checked overflowing range
length still raises before this route, matching Python. User callbacks execute
without source/heap borrows. Errors retain exact original-program/callback
frames and messages; CPython standard-library implementation frames are not
fabricated. Counts use the original shortcut comparisons for supported
builtin types, including a one-item selection for `1.0`. An invalid count
can raise during the length comparison, range construction or the slice
after a full sort. Custom count/index/ordering protocols require
additional adapters.

The six `bisect`/`insort` names use the same list storage adapter, including
read-only function parameters, shared rows, empty lists, and immutable scalar
or tuple comparisons. Explicit argument expressions run before checked `lo`/`hi`
conversion and before borrowing the captured list. Captured source functions,
closures, lambdas, builtin adapters and bound methods can serve as `key`, as can
`None`. Search applies the key only to visited existing elements; the probe is
already a key. Insertion computes the inserted item key once before checking
negative bounds or taking the default length, then inserts the original item.
Each visited element is retained while its temporary list borrow is released
before the callback, preserving source mutations, aliasing and callback errors.
Binary search uses O(log n) visits without copying the source list.
Arbitrary sequence protocols and custom/fallible comparisons remain unfinished. Module/member aliases and local imports retain their
resolved identities. These adapters support all integer modes; BigInt/float
comparison is still a separate unfinished requirement. Canonical heap/bisection
imports also work inside typed class, closure and linked-module frames. Captured
callee and argument values retain evaluation order, source-list identity and
argument effects before binding/bounds errors. Frame bisection dispatches finite
scalar/list alternatives and raises builtin ordering errors only for elements
actually visited. Custom index/sequence/ordering protocols,
heap stream selection and native-member starred expansion remain explicit
positioned diagnostics. Ordinary vector-only programs retain their direct path.

Module members and standard-input references share a lexical identity resolver.
Function specializations preserve the presence of global names even when their
values are not static callable references. This common reference context is
also used when validating cached specializations and calls between functions.

The frontend owns shared fixed-call signatures used by ordinary functions,
class constructors/methods, and supported module calls. Explicit argument
expressions retain source evaluation order before their values are projected
onto positional-only, ordinary and keyword-only parameters. The binder consumes
captured defaults without reevaluating their Python expressions. Class input
aliases retain a bound flag, so reading an unset alias reports its Python
name error before performing input or copying another alias.

Canonical builtin `divmod(a, b)` uses the shared quotient/remainder kernel on
frames, including saved builtin aliases, passed callables and class fields.
Integral and boolean inputs return an integer pair in every integer mode;
fixed-width normalization follows the same rules as `//` and `%`. Negative
operands retain floor division and divisor-signed remainders. Binary64 pairs
work in every integer mode, including signed zero, and fixed-width modes also
accept mixed integral/binary64 inputs. Explicit argument effects precede binding
and operand errors. Mixed BigInt/binary64 conversion, unproved fixed-tuple identity
and user `__divmod__`/`__rdivmod__` dispatch remain positioned boundaries.

Captured builtin `pow(base, exp, mod)` calls on typed frames support integral
arguments in every integer mode, including negative exponents with modular
inverses, signed moduli, keyword binding and Python arithmetic/binding errors.
They share the ordinary integer arithmetic implementation. Saved aliases and
the canonical `builtins.pow` binding preserve callee-before-argument evaluation.
Two-argument integral calls and `**` accept dynamic exponents. After operand
normalization, a nonnegative exponent returns an integer; a negative exponent
converts both integers to binary64 in order and returns a float. Zero-to-negative
power and BigInt conversion overflow retain their Python exception types.
Fixed-width positive results wrap at the selected width; BigInt results remain
exact. A dynamic result uses a finite integer/float carrier. Passing it to
`range` checks the actual integer-index type after all call arguments have been
evaluated, so an integral-valued float still raises `TypeError`. A binary64 base
with an integral exponent returns binary64, retaining signed zero, NaN,
infinities, zero-to-negative errors and finite-result overflow errors.
Floating exponents accept builtin int/bool/float bases on the typed native
path. A negative finite base with a nonintegral exponent produces an immutable
complex value; other successful cases produce binary64. Literal real-result
proofs use the selected integer width, so an overflowing integer literal is
never assumed positive. A base built with `+`, `*` and `/` from non-negative
float or 64-bit integer literals, or from module names bound once to such a
value, is proved non-negative; with a float operand or a quotient no integer
wrap can occur, so its power is real and stays on the scalar path. Unknown
signs use a finite real/complex carrier.
Print, `str`, `repr`, empty formatting and truth testing support both results;
`int` and `float` reject an actual complex result with the Python type name.
Both source operands and all explicit call arguments evaluate before arithmetic
conversion and power errors. Signed zero, NaN, infinities, underflow,
zero-to-negative errors and finite-result overflow follow the binary64 power
rules. This implementation uses Rust floating operations and does not embed
Python source or a Python execution engine. Other complex arithmetic, comparisons,
nonempty complex numeric formatting, custom `__index__` objects and unfinished
user operand special methods retain positioned `E006` diagnostics.

Definition-time defaults on the typed frame path run once in their original
execution scope, including mutable defaults and calls with effects. Optional
typed module cells distinguish an unset name from `None`, preserve shared list
identity and let functions read the latest assigned global value. Local and
parameter bindings keep their own representations. Finite source-function
values use typed references in module/local bindings, arguments, results,
conditionals, supported containers and object fields. Rebinding or deleting a
module function name updates its optional cell; saved references retain their
original identity and defaults. Calls capture the current callee before their
arguments and dispatch directly to the selected compiled Rust function. Valid
call-only aliases retain their ordinary static path. Supported captured builtins
share the canonical binding and typed captured-argument adapters; mutations of
the `builtins` namespace also affect subsequent builtin fallback reads, while
previously saved aliases keep their value. Repeated definition instances,
callable objects, function
metadata and general
dynamic namespaces still require implementation.

Class-body reads of an already published module function retain its actual
callable identity and defaults when its name shadows a builtin. Publication and
binding presence are proved separately from payload stability: supported later
assignments remain in the typed dispatch union, and only an impossible
missing-name builtin fallback is removed. Single unconditional module stores use the same original namespace lookup
after publication, including unresolved producers, real `None`, noncallable
values and captured function/closure/method payloads.
Deletion, exception-alias cleanup, reflection and unproved namespace access keep
conservative handling. An unbinding inside an entirely unreferenced ordinary
module function can be ruled out using all source units' official references;
implicit module protocols and imported/member/callback references cannot use
that proof. Decorated module-function publication remains an explicit boundary.

Reading a supported ordinary instance method as a value captures its receiver
in a fresh typed method object. Saved, returned and container-held methods use
the same original function signature and defining module as direct calls.
Repeated reads of the same function/receiver compare equal but have distinct
identity; copying a saved method preserves its identity. Immediate method calls
keep their direct call path. Unbound class methods, descriptor overrides,
`staticmethod`/`classmethod`, method metadata and cyclic receiver ownership still
require implementation.

Positional variadic functions and lambdas capture `*args` in shared immutable
runtime tuples. The common signature binder handles positional-only, defaults,
keyword-only parameters and captured bound receivers before entering compiled
Rust functions. Empty packs use the canonical empty tuple; nonempty calls create
fresh tuple objects and preserve mutable element aliases. Stored/returned packs,
ordinary iteration, indexing, unpacking, display, equality and identity use the
same typed representation. Source calls also pack extra explicit keywords into
a fresh `**kwargs` dictionary in evaluation order, including keys that match
positional-only parameter names. Invalid source-function bindings raise Python
`TypeError` before the function body runs. Expanded calls into `**kwargs`
signatures retain a positioned diagnostic.

Call-site `*iterable` expansion supports typed lists, fixed/runtime tuples,
ranges, strings, bytes and registered lazy iterators for compiled source
functions, lambdas, captured closures and bound methods, plus builtin `print`.
Several positional segments share the normal signature, default and
keyword-only parameter binder. The captured callee and argument expressions run
in Python order; a sole starred positional source is materialized after keyword
expressions, while mixed/multiple positional segments expand eagerly. Iteration
finishes before binding errors, and expanded mutable elements retain their
identities. Proved ordinary typed sequence print calls retain their existing
direct adapter. Other builtin/member/constructor expansion adapters and
`**mapping` keyword expansion remain unfinished, with specific positioned
diagnostics.

Explicit `raise` supports canonical `ValueError`, `TypeError`, `RuntimeError`
and `StopIteration` classes, captured class aliases and stored instances. Each
constructor keeps its actual typed builtin arguments; mutable list/tuple
payloads retain sharing. Evaluation order, class identity, instance identity,
truth, `str`, `repr` and exact predicates for these builtin types use native
exception carriers. Custom argument display, recursive exception arguments,
subclass construction and exception metadata attributes remain diagnostics.

Stored exceptions retain logical traceback locations across suppression and
later raises. Cleanup records implicit context separately from the direct cause
created by the generator `StopIteration` rule. Current context states are used
for cycle cuts and display; trace states participate in the existing native
cycle collector. This does not implement Python frame objects. Combining a
raised stored exception with `id()` remains a positioned capability boundary
until complete frame-local lifetime roots are represented. Bare re-raise,
`raise ... from ...`, `try`/`except` and custom exception inheritance are separate
capabilities. Generator consumers require their proved exception protocol before
using the direct-cause conversion.

Named nested functions have canonical lexical definition identities and typed
per-invocation environments. Returned and sibling functions preserve captured
list aliases, late writes, `nonlocal` updates/deletion and per-instance mutable
defaults. Nested recursive calls share their enclosing environment while each
factory invocation creates a distinct one. Unset captured names retain their
Python `UnboundLocalError` or free-variable `NameError`, including source frames;
binding errors retain nested qualified function names. Unentered lexical scopes
do not force frame selection or evaluate dormant defaults. Reexecuting a nested
definition in one enclosing invocation, non-definition writes to that callable
binding, and closure/object graphs requiring cycle collection remain required
work and produce specific diagnostics.

Escaping lambdas use their original AST and official signature/body scopes.
Each expression evaluation creates a fresh typed function instance with its own
captured default values. Lexical captures and list-comprehension targets use
shared cells, preserving late binding, nested comprehension lifetimes and
first-iterable evaluation order. Official free-symbol information selects the
environment actually retained by a lambda. Direct lambda bodies created in
ordinary function frames can retain typed views of exactly their ordinary free
data cells, including cells owned by grandparent frames. Those cells remain
strongly shared with legacy sibling functions, preserving escaping aliases,
rebindings, deletion, defaults and lambda-instance identity. Captured callable
or object back-edges, nested lambda activation frames and static FunctionDef
binding views keep their existing lifetime boundaries; this phase does not
weaken genuine closure-cycle checks. Source-generator parents and yielding
lambda bodies do not enter this ordinary capture-view ABI; supported source
generator frames retain their own real lexical environment instead. Yielding
lambda bodies and unsupported suspended payloads keep their positioned
diagnostics. Named functions and lambdas share
the same finite callable carrier and direct Rust dispatch. Imported lambda
lifetimes, reflection and cycle collection remain
required work.

Stored `iter`, `filter`, `map` and `zip` values on the frame path have concrete Rust
cursor and callback payloads. Aliases share their cursor and exhaustion state;
callbacks run only when a consumer requests an element. Builtin list, fixed
tuple, range, text and byte sources use typed adapters, including finite source
alternatives. Unicode text advances a byte cursor by each character's UTF-8
length. Source borrows finish before callbacks, so source mutation and recursive
pulls retain Python's evaluation order. These adapters do not interpret Python
instructions.

`map` accepts multiple sources and the Python 3.14 `strict` keyword. It pulls
sources from left to right and stops at the shortest; later calls retain any
consumption that occurred before the shorter source ended. Strict length
mismatches and deferred callback/signature errors retain the original source
frames. The callback uses the same captured-value calling convention as a
normal compiled call. The ordinary immediate integer-word parsing path remains
available when no cursor is saved.

`zip` shares the ordered multi-source cursor kernel, including zero/one/many
sources, the `strict` keyword, aliased inputs and partial consumption before
shorter-source termination. Its results preserve the shared handles of mutable
elements. Finite iterator alternatives propagate deferred element requirements
to each possible source; callbacks retain their original defining scope and
arguments. Existing immediate sorting, set construction and unpacking consumers
retain their ordinary direct path when no stored cursor is needed. General
tuple-object identity and arbitrary iterator protocols remain separate work.

Class values, method signatures, fields, and list elements use the shared
scalar, `TupleType`, `ListType`, `MaybeType`, `NullableType`, and `UnionType`
descriptors. A storage renderer preserves shared instance/list handles. Immutable
values entering allocation members use the common directional value constraints;
a container join does not widen the value inserted into it. The class scope and
control-flow planner still needs migration to the shared semantic graph. Proved
shared mutable handles retain identity through nullable method/function results.
Identity-sensitive floating-point container comparisons remain outside this proof.

Resolved local list bindings retain directional value summaries separately from
their mutable allocation cells. Branch and loop joins can select independent
lists with different element layouts without changing surviving aliases to
either producer. Actual stored binding types govern assignments and later
reads, including lists unpacked alongside a captured source function. Solved
allocation provenance selects this typed frame path before emission when a
binding can choose different list layouts; uniform primitive list choices keep
their ordinary backend selection. No list contents are copied to reconcile a
binding's alternatives.

Tuple literals use independent constructor position schemas. Reanalysis can
widen the stored tuple ABI without changing an operand's earlier guarded point
type or unifying independent list allocations. Pending producers remain
pending until the shared analysis reaches its fixed point. Generation converts
each operand into its constructor position while preserving mutable handles,
evaluation order, real `None` values and unbound-name errors. Methods on
tuple-projected finite unions of list layouts still need their own adapters.

A resolved call graph selects ordinary Rust functions for small acyclic class
call paths. Recursive components, their callers and longer chains retain the
typed compiled-future stack. The same typed frames support classless recursive
functions, module writes and definition-time default captures. Selection uses
canonical lexical bindings and reached callable identities before lowering;
lowering failures never select a different backend. Pure call-only aliases can
retain their proved definition identity, while unproved rebinding/deletion is
diagnosed. Both representations share logical recursion depth checks and error
frames. Constructor initialization retains its single Python call frame. These
are compiled Rust function bodies, with no generic source instruction dispatch.

Concrete field reads may be reused inside a loop only when its receiver binding
is stable and the loop has no attribute stores, user calls or inner lexical
scopes. Cache values are initialized at the first actual getter, then dropped at
loop exit. Mutable field contents retain their shared handles. Zero-trip paths,
missing attributes and argument effects keep their original order. This proof
uses the currently closed object/protocol surface; additional dynamic protocols
must extend its effect analysis before using this optimization.

Synchronous class-path list comprehensions use the common producer and generator
plans to emit typed loops. Their first iterable is captured in the enclosing
namespace; targets, later iterables, filters and elements use an isolated logical
scope. Reused target names have separate typed versions, zero-iteration targets
do not escape, and calls retain the callee's lexical namespace. List iteration
loads one shared element handle at a time and releases its borrow before a
callback or compiled function call. Frame set/dict comprehensions use these same
logical plans and scopes, with dictionary keys evaluated before their values.
Escaping generators, async clauses, walrus assignment and arbitrary iterator
protocols remain unfinished.

Nested class-path lists retain shared handles at each mutable level. Fresh list
expressions allocate distinct containers; copy, concatenation, repetition,
extension and in-place repetition preserve inner identity. Existing canonical
list methods operate on these handles, including recursive built-in equality,
search and supported lexicographic list/tuple sorting. Instance equality uses
default object identity rather than structural field equality. Acyclic instance
fields retain shared child handles; deleting a field clears its presence state
without changing surviving aliases. Missing fields remain distinct from fields
containing `None`, including after deletion. Descriptor deletion and finalizers
remain required protocols. Recursive container storage layouts and possible
instance/list ownership cycles remain conservatively rejected. Direct plain-class
cycles use the restricted collector described below. Mixed mutable
alternative carriers, custom comparison protocols and floating element identity
rules remain explicit boundaries.

The shared frontend supplements Python 3.14's inlined list/set/dict tables with
logical comprehension scopes. Official table objects and existing scope IDs are
retained. Targets belong to the appended scopes, while free reads, walrus writes,
class namespaces and nested lambda/generator scopes retain their lexical owners.
This metadata does not itself implement an otherwise unsupported language feature.

Ordinary direct-AOT dictionary comprehensions also consume these original AST
plans. Proved immutable key/value layouts use insertion-ordered typed storage;
integer-only fixed-width dictionaries retain `NativeDict` and native integer
operations. Nested clauses, tuple targets and filters preserve evaluation order,
isolated iteration bindings and key-before-value evaluation. Direct integer
dictionary `copy()` delegates to the checked physical-copy helper and creates
independent dictionary storage. Mutable values retain the existing shared-frame
capability requirements; enclosing-scope walrus writes and captured dictionary
methods remain separate explicit boundaries on the ordinary path.

Exact builtin list methods share typed signatures and operation lowering across
owned vectors and shared class-scope handles: `append`, `insert`, `remove`, `extend`,
`clear`, `reverse`, `copy`, `sort`, `index`, `count`, and `pop`. Receiver names,
fields, and checked row indices are captured before explicit arguments; contents
are borrowed afterward. A callback replacing a class field therefore does not
change the already selected list. Owned row projections retain conservative
parent mutation checks. Class sorting supports proved captured callable keys
through the same compiled-call ABI, including saved bound methods. General
identity-sensitive float search remains required work.

Canonical `list.extend` also consumes native ranges, fixed and homogeneous
tuples, text/bytes, map/filter/zip/enumerate cursors, immediate/retained generator
expressions, source generators and supported source `__iter__` results.
It acquires the iterator before consulting the original iterable's length,
retains original receiver identity across argument and protocol callbacks,
and appends incrementally without borrowing destination storage across a
callback. An iterator failure retains earlier appended values. Self-extension
of an actual list retains its snapshot path; an existing list iterator remains
live. Existing list-to-list generated code is unchanged.

Builtin-list `+=` uses the same ordered iterable extension protocol for ranges,
tuples, text/bytes, bytearray, registered cursors, generator expressions, source
generators and supported source iterables. It retains the list object and its
shared mutable elements. The original target owner/index and old list are
captured before the right operand; the original target store occurs after
extension, including any setter/index failure after partial mutation. Source
numeric special methods retain their original priority: a right operand's
`__radd__` may finish the operation, and `NotImplemented` continues to builtin
sequence extension. No destination borrow crosses an iterator or hint callback.
Finite iterable alternatives retain each actual list branch's snapshot path;
list-to-list generated code and proved owned-vector method paths are unchanged.
Unsupported finite receiver combinations, custom hints and source iterator
return protocols retain positioned diagnostics.

Callback-free builtin range/tuple/text/bytes sources use direct Rust loops.
Nonescaping fresh function-local lists can retain owned `Vec` storage for these
extensions. Checked range lengths and hint reservations preserve overflow and
allocation errors; custom source `__len__` calls retain their effects and
TypeError suppression. Iterator constructors publish an explicit absent-slot or
implemented remaining-state hint certificate. Canonical accumulate, chain,
islice, pairwise, product and choice iterators use their actual absent hint;
repeat, range, live builtin sequence and deque cursors use checked current
state. Reverse text cursors count remaining Unicode codepoints in Unicode mode.
For a forward `iter()` source with finite iterable and noniterable alternatives,
only alternatives that can produce a cursor require a remaining-length hint.
Invalid alternatives raise their usual `TypeError` during iterator construction.
A missing provider certificate stays unknown. Custom `__length_hint__` methods,
stored `extend` method references, and existing general exception-handler or
suspended-raise gaps are diagnosed.

Forward builtin dictionary and live key/value/item-view cursors retain their
actual typed owner, a logical entry position, and the original remaining yield
budget. They follow CPython 3.14 entry-log growth, compaction, deletion and clear
history rather than enumerating reusable storage slots. A transient size change
makes the length hint zero without poisoning it; restoring the size before the
next pull recovers the hint. A failed size check remains sticky. Exhaustion and
a keys-changed error release the cursor owner, while a size error retains it.
Value replacements remain live, and cursor aliases share the same state.

Cursor construction and extension require a proved constructor/copy origin.
The proof covers supported plain dict literals, comprehensions, typed pair
iterables, mapping constructors and copies, and their supported Counter and
defaultdict construction/copy policies. It preserves the distinct dense/sparse
copy thresholds, keyword preallocation and literal allocation history. Canonical
no-argument dict.clear resets that history without replacing the aliased owner.
Custom mapping-key protocols, unproved dynamic or cyclic origins, chunked dict
literal allocations, and reverse dictionary providers retain precise diagnostics.
Sources with no dictionary cursor keep the previous ordered-store helper and generated
list-to-list extension code.

Canonical dict.popitem is supported directly in typed frames and through stored
builtin method references, including Counter/defaultdict receivers. It removes
the last inserted live entry, preserves the original key representative and
mutable value identity, and raises KeyError on an empty dictionary. Receivers
are captured before argument effects; all supplied arguments finish evaluation
before the zero-argument signature error. Inherited methods report the defining
dict signature and do not invoke a defaultdict factory. Captured aliases retain
their owner across rebinding, with Python method equality and lookup identity.
Immediate framed calls do not allocate a bound-method wrapper. Existing supported
ordinary zero-argument calls keep their previous fast backend and generated code.
New framed/captured popitem admission uses the same closed constructor/copy
origin certificate; it does not bypass unsupported custom mapping-key protocols.
Direct source ordering objects use the fallible rich-comparison sorter described
below; nested container keys with source ordering callbacks remain a boundary.

`list.insert(index, value)` clips an accepted signed index to the current list
length, checks structural growth, and reports an index outside the platform's
signed size range before borrowing the list. `list.remove(value)` deletes the
first Python-equal element or raises `ValueError`; integer/boolean, text/bytes,
proved tuples, nested shared lists, and default instance identity use their
existing equality adapters. Receiver and argument evaluation retain shared
object identities even when an argument rebinds the receiver field. Removal
captures only the visited shared payload, releases its read borrow before
comparison, and takes a new mutable borrow after comparison. Custom `__index__`
or `__eq__`, floating-object identity (including NaN), and cyclic ownership
remain explicit diagnostics. The live-list storage proof also allows insertion
or removal during ordinary list iteration without borrowing the whole sequence.

On typed compiled frames, `sorted` materializes its input before converting
`reverse` or diagnosing unsupported keywords, then evaluates a captured key
once per element. `list.sort` exposes the temporary empty receiver during key
calls, restores its detached storage on errors, and reports mutations after
key/comparison success. Shared element handles preserve object identity. Stable
native sorting supports real numeric, text/bytes and proved structural keys.
Direct source ordering objects reuse the registered `__lt__`/reflected `__gt__`
call ABI and fallible stable Powersort kernel. Source class identity is checked
for every key before selecting CPython's homogeneous comparison schedule,
including its extra left-method attempt after `NotImplemented`. Heterogeneous
keys retain generic rich-comparison order. Callback effects run with no list
borrow held; detached-list visibility, exceptions and modification errors keep
the existing in-place sort rules. Floating NaN schedules and nested container
keys that invoke user ordering methods remain positioned boundaries.

Ordinary class lowering currently supports concrete typed instance fields,
constructors, fixed method lookup, tuple results, instance/list aliases, and
recursive methods. Missing fields use typed optional storage. Compiled Rust
futures run on an iterative executor; both successful deep calls and exception
unwinding avoid dependence on the native stack. This separate class proof
still needs integration with common semantic lowering. Inheritance, general
user-defined descriptors, metaclasses, cyclic field layouts and incompatible
field/result types remain explicit implementation gaps.

Template literals evaluate original interpolation values and nested format
specifiers in Python order. Typed template members expose `strings`, `values`,
`interpolations`, and the interpolation's `value`, `expression`, `conversion`
and `format_spec`. Stored payloads retain mutable references. Direct template
iteration, display, constructors and recursive template payloads remain
positioned diagnostics.

A canonical `functools.cached_property` decorator caches a successful source
method result in the instance's ordinary attribute slot. Assignment shadows
the descriptor and deletion allows the next read to recompute. Getter failures
leave the cache untouched by the descriptor, and a slots-only receiver raises
Python's `TypeError`. Class-side descriptor metadata and standalone descriptor
construction remain positioned diagnostics.

Canonical `@property` and `property(fget, fset, fdel, doc)` retain owned typed
descriptors over real compiled callbacks. Constructor aliases, captured defaults,
closures and defining modules retain their original payloads. Instance reads
call the getter once; assignments and deletion call the provided setter/deleter
and ignore their return value. Missing callbacks keep Python's `AttributeError`
and noncallable callbacks keep their call error. Data-descriptor precedence
prevents instance fields from bypassing a read-only property. Class reads and
aliases preserve descriptor identity. Class creation performs the builtin name
initialization in ordinary class-namespace insertion order, including shared
descriptors assigned to multiple names or classes.

This adapter requires ordinary exact instance receivers and fixed descriptor
presence. Same-name `@item.getter`, `@item.setter` and `@item.deleter` definitions
publish a fresh property and keep earlier aliases intact. General property update
method calls, descriptor metadata, dynamic class replacement/deletion, class assignment-expression
publication order, inherited/metaclass lookup, custom getter metadata callbacks
and property-containing ownership cycles retain specific positioned errors.
Instance dictionary emulation and unsupported finite receiver projection are
rejected explicitly; they cannot bypass property lookup.

Class data namespaces and nested plain classes use the existing linked class
reference carrier. Definitions and private names retain their official source
scope owners; identically named nested classes remain distinct. Class-local
name reads use their initialized namespace before module fallback, while method
globals do not capture the surrounding class namespace. Class scalar/list data
supports aliases, rebinding, deletion, and instance lookup with instance-field
precedence. Hidden namespace storage is excluded from `globals()`. Method
attribute reads retain the actual function reference created after default
capture. Rebinding/deleting method descriptors, class metadata dictionaries,
arbitrary metaclasses and finite alternatives in class constructor dispatch
remain explicit diagnostics. Class-local reads that need a builtin fallback
also require a further lookup adapter. Compiler-created class metadata
references/assignments remain explicit diagnostics. The native traceback formatter does not currently
add CPython's optional spelling suggestions to `NameError` messages.

## Additional class-frame builtins

Canonical `copy.deepcopy(x, memo)` and `copy.deepcopy(x, memo=...)` can share
an initially empty builtin dictionary across calls. Repeated copies of the
same source reuse its snapshot, and the memo keeps originals alive to preserve
identity. The supported copy graphs include native lists, packed arrays,
shared runtime tuples and atomic leaves. The memo may be aliased or cleared
with `.clear()`. Reading or manually changing memo entries, custom memo
mappings, recursive graphs, and inline tuples holding mutable fields require
separate native storage support.

Canonical `float.fromhex(text)` parses hexadecimal floating-point strings
at runtime in every integer mode. It implements binary64 round-to-nearest,
ties-to-even, including subnormal boundaries and underflow, and preserves
signed zero, infinities and NaNs.

Source `__getitem__`, `__setitem__`, and `__delitem__` receive a typed
`slice` object for bracket syntax with integral or omitted bounds.
`slice.indices(length)` normalizes positive and negative steps, including
arbitrary-width lengths in BigInt mode. The bundled `SortedList` uses the
same path for slice reads and deletion.

Zero-argument `super().name` can read a stable base property or retain a
bound source method. Lookup starts after the lexical class in the source
inheritance chain and binds the actual instance.

`operator.getitem`, `operator.setitem`, and `operator.delitem` evaluate
the receiver and arguments in order and use typed item operations.
Original source item methods can receive a stored slice as the key.

`operator.itemgetter` can retain runtime keys in its native callable payload.
Supported builtin sequence and dictionary lookups use their typed subscript
operations in key order.

The implicit `__spec__` is `None` in the entry script and a distinct
identity for each imported source module. The native adapter supports
identity and truth checks. Inspecting or mutating import-spec fields
requires a separate adapter.

The fixed-name linker accepts a computed `__all__` when it can derive the
ordered string sequence from original source bindings without executing
the program. Helpers that depend on input, effects, or mutable shared data
receive a positioned diagnostic.

Module-level writes to `__name__` use the linked namespace. Functions
read and update the globals of their defining module. Observing a class
or function's definition-time module metadata after a possible rebind
requires separate metadata storage and receives a positioned diagnostic.

Source function default metadata uses the defining module's captured state.
The typed binding supports same-arity positional replacement and indexed
updates to homogeneous keyword defaults. Removing defaults or replacing
the whole keyword mapping requires runtime missing-argument binding.

Observable module and lexical exception targets are cleared as the
handler exits, including return and error exits before `finally` runs.

Module `__package__` updates share its linked namespace. A module with
relative imports requires dynamic import resolution to accept such a write.

Generator parameters and lexical captures may retain linked module
references across suspension. Module lookups read the shared namespace
when the generator resumes.

Class-body generator expressions create the first iterator immediately in
the class scope. Later clauses and yielded expressions use the original
enclosing lexical or module scope. The class cell and nested lambda
qualification are retained.

A non-`None` explicit `itertools.accumulate` seed and the callback results
determine the accumulator layout. Source items seed it only on the
`initial=None` path.

A plain function-local class with an inert body binds a fresh class
reference on every execution. Local classes with base expressions,
decorators, methods, or executable class bodies keep positioned diagnostics.

Self-only list elements and dictionary values use non-owning self slots.
The allocation must be proved to execute once, and the result of an
indexed read retains the original container. Self-only lists display each
recursive element as `[...]`. Mutually recursive builtin containers and
recursive comparison need additional storage protocols.

Module-scope loop definitions capture defaults before publishing a new
function object. Previously saved functions retain their own defaults and
all versions read the live defining-module globals. Repeated decorators
and default metadata reflection on those functions require other adapters.

Ordinary module-level multiple inheritance uses C3 linearization for
inherited fields and methods, including diamond hierarchies. The native
class references retain the actual bases and MRO. Cooperative `super()`
through a multiple-inheritance hierarchy and dynamic class layout changes
keep positioned diagnostics.

`types.MappingProxyType` and dictionary views' `.mapping` retain the
original typed dictionary storage. Changes made through the original
mapping are visible through the proxy and its views. Indexed assignment
and deletion through a proxy raise `TypeError`.

Standard builtin generic aliases such as `list[int]` and `dict[str, list[int]]`
can be constructed and used as runtime values. Their origin, arguments, empty
type parameters, names, representation, equality and identity are observable.
An invalid parameterized generic in `isinstance` or `issubclass` raises only
when checking reaches that entry. The native path supports closed builtin
class arguments, nested aliases, `None`, and `...`. Calling an alias and its
runtime type variable substitution require separate support.

Fixed imports in ordinary class bodies use the linked module loader, preserve
private-name mangling and bind the class namespace in source order. Conflicts
with slots and imported NamedTuple field defaults retain positioned diagnostics.

Independent construction sites for an eligible plain source class can each use
typed instance fields and method bodies. This supports distinct callback and
element types in multiple ACL SegTree instances. The proof requires constructed
bindings in the entry module or a function, with uses limited to instance
attributes and immediate method calls. Code that observes class or method
identity keeps the canonical class layout.

Saved source bound methods expose `__name__` and the original receiver via
`__self__`. Bound methods with a captured class-slot function expose that
same callable through `__func__`, including inherited classmethods. Later
class-slot changes leave the saved callable intact. Finite method families
select the metadata of the actual receiver and function.

Fixed-name imports respect the conversion runtime's CPython builtin and
enabled frozen module priority before searching local source paths.

`re.findall` lowers a supported literal text pattern through the CPython
regular expression parser. Character predicates and greedy repetitions
run in a native scanner. See the API support table for pattern and flag
coverage.

`operator.length_hint` reads builtin container lengths and remaining lengths
from supported cursors. Ordinary source `__len__` and `__length_hint__`
methods preserve Python's fallback and validation rules. Materializers that
need a retained custom hint callback continue to emit a positioned diagnostic.

Fixed tuples support `is` and `is not` for proved lexical aliases, the
canonical empty tuple, different fixed sizes, and distinct runtime tuple
literals. These proofs retain the ordinary tuple storage and operand
evaluation order. Identity across unproved rebindings or escaping tuple
producers remains a positioned conversion boundary.

Canonical `random.sample` accepts integer list or tuple counts. It builds
exact cumulative counts, uses the existing sample draws on range indices,
and selects original population values by the resulting ranks.

Call sites can expand literal keyword dictionaries with constant string
keys. Each dictionary is evaluated in source order, and duplicates between
argument groups raise at their original merge. Dynamic mappings and mixed
starred positional and keyword expansion remain positioned.

Dictionary displays can merge ordinary typed mappings with `**`.
Each operand is evaluated in source order. Later entries overwrite values
while retaining the first key's identity and order in the result.
Sources that need a custom mapping protocol remain positioned.

Source class and class-syntax NamedTuple constructors accept `*args`
when every expanded operand has a fixed tuple layout. The callee and
operands retain their original evaluation order. Tuple fields bind directly
to the original constructor signature, including defaults and explicit
keywords. Runtime-length positional expansion at these constructors
remains a positioned conversion boundary.

Native `ExceptionGroup(message, exceptions)` accepts a typed string and
list or tuple of native exception instances, including nested groups.
`except*` splits matching leaves into subgroups and runs the clauses in
source order. Unhandled and bare-reraised leaves retain their original
nesting and traceback. New handler errors are combined with any remainder.
Subclassing groups, `BaseExceptionGroup` construction, and metadata such
as `args` and `exceptions` remain positioned conversion boundaries.

Direct `NamedTuple` source method calls bind the actual typed tuple
receiver, preserve the ordinary default and keyword binding rules,
and evaluate the receiver before arguments. Stored bound record methods
and calls from another module remain positioned.

Canonical `copy.replace(record, **changes)` supports generated source and
functional NamedTuple records. It preserves the nominal record class and
shallow field references, while allowing supported replacement field types.
Unknown fields and malformed argument bindings raise `TypeError` after argument
evaluation. Dataclass and arbitrary `__replace__` dispatch require separate
support.

NamedTuple `_replace` keeps shared fields and accepts new supported field
types. `_asdict` returns a fresh dictionary in field order. `_make` consumes a
typed iterable before checking its length. Stored helper callables and
`**` expansion retain positioned diagnostics.

Functional `typing.NamedTuple` and `collections.namedtuple` declarations
with literal names and fields compile to the typed tuple layout. Constructors
retain field order, keyword binding, tuple indexing and record formatting.
Runtime factories and dynamic field declarations remain positioned.

Source classes can inherit canonical `abc.ABC` and declare ordinary
`@abstractmethod` methods. Missing implementations are inherited and
prevent construction with `TypeError`. The native boundary covers
`ABCMeta`, virtual registration, composed abstract descriptors and
dynamic abstract namespace changes.

A class-body `functools.partialmethod` can retain a plain source function
and immutable arguments. Instance access binds the actual receiver before
the captured positional arguments. Explicit call keywords override the
captured values. Unbound access through the class and arbitrary descriptor
targets remain positioned.

When a source instance has ordinary `__len__` and `__getitem__` slots,
`reversed()` can capture its initial length and lazily read its indices
in descending order. An explicit `__reversed__` still takes precedence.
An index or stop error exhausts the cursor. Other callback errors
propagate and exhaust it. List construction, sorting and list extension
request a fresh length hint following [CPython 3.14.4](https://github.com/python/cpython/blob/v3.14.4/Objects/enumobject.c#L426).

Typed iterable packs passed with `*` construct Cartesian products at their
runtime rank. Fixed tuples passed to `product` and `groupby` preserve the
original per-position argument types and callable binding.

A source-generator frame can retain `itertools.product` across yields.
The ownership check follows the materialized pool elements, and the cursor
keeps its exact position and shared aliases when the generator resumes.

Literal-name `getattr`, `hasattr`, and `setattr` use typed source-instance
fields. They distinguish a missing field from one containing `None` and
share mutations across aliases. An explicit default for `getattr` is
evaluated before the field read. Dynamic names, descriptors and lookup
hooks through these builtins remain positioned boundaries.

Source `__new__` methods use Python’s implicit static method binding. Direct
class calls and retained class references pass the actual requested class
through the original signature and defaults. A result outside the requested
class hierarchy passes through directly. Running the initializer on a same-class
or subclass result and replacing the static allocator descriptor remain
positioned conversion boundaries.

Native `contextlib.nullcontext` enters with the supplied typed value and
retains shared mutable payloads. `contextlib.suppress` accepts supported
exception classes and tuples of classes. Native exit requests are covered
by `suppress(BaseException)`. Exception groups, runtime-selected class
alternatives and direct contextlib manager attributes remain positioned
conversion boundaries.

Source-instance attribute lookup invokes a retained `__getattribute__`
before field or descriptor lookup. A retained `__getattr__` can receive the
name of a missing ordinary field after the native presence check. Call
arguments are evaluated after the hooked lookup returns the callable.

Reads of a source non-data descriptor call `__get__` with the actual class
and the instance, or `None` for class access. Each lookup retains the
descriptor's original identity and observes instance-field overrides.
Source data descriptors requiring `__set__` or `__delete__` remain positioned.

Source `__set_name__` hooks receive the owning class and assigned name in
class namespace insertion order, before the class name is bound. The target
objects are captured before any hooks run. A failing hook keeps its original
exception and receives the Python 3.14 class-publication note.

Typed dictionaries can use retained source-instance identities as keys
when their classes preserve builtin identity equality and have a default
or effect-free constant integer hash. Arbitrary hash or equality callbacks
and sets of source instances retain positioned diagnostics.
Typed sets of one ordinary source class can use default identity hashing for
construction, membership, mutation, copying and equality. Traversal, pop and
display still need address-dependent order, and set keys with custom hashes
retain positioned diagnostics.

Explicit standard `struct` layouts compile to fixed Rust byte operations for
integer, boolean, padding and fixed-width bytes fields. The `=` order follows
the Rust target. Range, argument count and buffer length are checked. Layouts
that need native C alignment, runtime parsing, floating-point pack/unpack or a
custom buffer protocol have positioned diagnostics.

Dictionary key and item views support `&` with other key/item views and
builtin sets or frozensets when the possible result elements have native
hash keys. Operand sizes select the scan order and retained elements,
following [CPython 3.14.4](https://github.com/python/cpython/blob/v3.14.4/Objects/dictobject.c#L5824).
Other view set operations and arbitrary iterable operands remain positioned
conversion boundaries.

Deleting an ordinary linked source-module attribute clears its live binding
once. Aliases observe the deletion, an existing `from` import retains its
value, and deleting a missing attribute raises `AttributeError`. Literal-name
`hasattr` consults presence separately from the attribute's value.

Native `collections.ChainMap` searches retained builtin dictionary or
`OrderedDict` layers in order. Subscript reads and positional `get()` see
changes to the original layers. The empty constructor produces a false
map, and truth testing reflects whether any layer has entries. Custom
mapping layers, iteration, and mutation through the ChainMap remain
positioned conversion boundaries.

Native `collections.UserDict` and `collections.UserList` construct independent
backing containers with shallow copies. Their `.data` attributes expose the
shared typed backing containers. Indexed reads and writes preserve this
sharing. `collections.UserString` retains its text and returns a fresh wrapper
for each integer index. Slicing, iteration, subclassing, and rebinding
`.data` remain positioned boundaries.

Native `enum.IntEnum` classes represent each member by a compact singleton
tag. Aliases share the first declared member's name and identity. Integer
lookup raises `ValueError` for values absent from the closed member table.

Reading a module-level function's `__annotations__` in its defining module
evaluates its typed annotations on demand and caches the first successful
dictionary. Readers share mutations to that dictionary. A failed evaluation
can be retried. Lazy reads from another function and cross-module reads
require a retained defining context.

Native module-level function declarations admit typed source decorators.
The decorator expressions run before defaults and are applied inside
out. The resulting value becomes the function name. If application
raises, any older binding remains visible.

Decorated ordinary classes declared at module level capture their decorators
before the class body and apply them inside out before publication. Typed
source decorators returning the same native class layout are supported.
A sole canonical `functools.total_ordering` decorator on a class without
source inheritance supplies derived comparison operators. Explicit root
methods keep their precedence, `NotImplemented` keeps reflected dispatch,
and secondary equality is short-circuited. Derived slots require boolean
results and are available through comparison operators. Runtime inspection
of generated methods and arbitrary replacement layouts remain unsupported.

Canonical `functools.wraps` transfers a typed source function's `__name__`,
`__qualname__`, `__module__`, and `__doc__`, and retains its exact
`__wrapped__` reference. The wrapper keeps its invocation, defaults and
identity. Custom `assigned` and `updated` and generic mutable annotation
or attribute dictionaries remain positioned.

`sorted` and `list.sort` accept source `__bool__` and `__len__` for
`reverse`. `sorted` consumes the iterable first. `list.sort` checks the
flag before detaching the live list. Both check it before extracting keys.


`iter(callable, sentinel)` uses a lazy native cursor for typed nullary
callables, including bound standard input methods. Sentinel equality or
`StopIteration` closes the cursor. Other invocation errors propagate.


`fractions.Fraction` reduces its exact numerator and denominator with a
positive denominator. Basic rational arithmetic and comparisons use exact
integer intermediates in every mode. Mixed float arithmetic follows
binary64 conversion, and finite float comparisons use the exact binary
ratio. Extracted Python integers follow the selected integer mode.

`SortedDict.items()` supports typed cursors and comprehensions over a
function-local dictionary. Its values retain their original identities
across nested generator suspension.

Bundled `SortedDict.keys()` and `SortedDict.items()` support intersection
with builtin sets and supported typed iterables, including reflected set
intersection. They read the live dictionary and return a builtin set with
the representatives from the candidate iterable. Item membership needs
supported value equality. A builtin dict keys/items view on the left, a
legacy sequence-only operand, and dynamic `Iterable` registration require
additional protocol lowering.


`functools.singledispatch` chooses an implementation using the first positional
argument and forwards the original arguments. Registering a function replaces
that type's implementation on the shared wrapper. A `bool` registration takes
precedence over `int`; other eligible values use the nearest supported builtin
class or the source fallback. Registration accepts a proved builtin class or an
original unshadowed builtin annotation on a source function.

A typed list read invokes its source index object's `__index__` method before
checking the current length of the captured list. The callback can change the
list or rebind its source name. Negative indices and index-size overflow use
Python's checked addressing. A source `__index__` returning bool still needs
Python's deprecation-warning protocol. Stores and slice bounds retain their
existing source-index diagnostics.

Native `itertools.compress` retains the original data and selector cursors.
Each step pulls data before its selector and evaluates the selector with
the existing Python truth protocol.

Native `itertools.takewhile` and `dropwhile` keep the typed source cursor and
stop calling the predicate as soon as it first returns false.

An absent root module in a single optional import can raise
`ModuleNotFoundError` inside an original protected branch. An
unconditional missing import has an E003 diagnostic. Missing submodules
of a found package and mixed import statements keep their existing
conversion diagnostics.

`import __main__` returns the existing entry module, even from an imported
helper. Attribute writes share the entry namespace. `from __main__ import x`
copies the current binding.

A fixed `from package import name` reads an explicit re-export from the
package initializer, even when a child module is also named `name`. This
typed path requires an acyclic initializer and a stable export binding.


`isinstance(value, dict)` and `issubclass(type, dict)` recognize the
bundled `sortedcontainers.SortedDict` ancestry. The bundled class keeps its
native sorted storage and its own dictionary API.


`math.degrees` and `math.radians` scale binary64 values directly. Degree
conversion overflows to signed infinity. On Unix, `math.cbrt` explicitly links
the platform math library to match CPython on the same target.

These follow CPython 3.14 on the class-frame path, with CPython's messages:

- An `array.array()` typecode can come from a private binding with one proved
  text value. The call retains the original argument's evaluation.
- `array.pop()` applies the signed-size index conversion to the actual
  value of a finite builtin alternative, preserving index error order.
- `array.extend()` selects typed storage from the runtime typecode of each
  array operand and raises on mismatches before changing the destination.
- Array copy protocols create independent packed buffers. Deep copies of
  supported nested containers preserve shared array references in the result.
- Assignment expressions in nested retained generator filters and results
  update the enclosing binding during the corresponding pull.
- Function result validation ignores returns that typed control flow never
  reaches, including a literal after an unconditional raise or exhausted pull.
- Positional expansion in `print()` preserves source display callbacks,
  nested printing, and partial output on a later display error.
- Indexed assignment through a finite choice of list, deque and array uses
  the selected receiver's typed storage and index rules.
- Indexed reads across finite dictionary and sequence alternatives preserve
  aliases and the selected receiver's lookup and bounds behavior.
- Indexed deletion among finite dictionary, list, array and bytearray
  alternatives applies the selected container's key and removal rules.
- Direct builtin integer bit methods validate argument counts and keyword
  arguments after operand evaluation, using the inherited integer
  descriptor name for boolean receivers.
- `set.remove()` and `set.discard()` distinguish unhashable queries from
  misses, including builtin set queries with a disjoint stored key family.
- `itertools.product()` validates the keyword argument count before
  keyword names, the repeat value or source iteration.
- Bytearray prefix and suffix methods borrow the original buffer after
  evaluating arguments, and support builtin buffer patterns and tuples.
- Ordinary unpacking assignment stores through typed dictionary
  subscripts, evaluating the keys after earlier target stores.
- Combinations and permutations constructors distinguish excessive
  keyword-only arguments from mixed argument-count errors.
- Core `heapq` min/max operations compare mixed integers and floats without
  rounding integers and preserve original item types and NaN ordering.
- `locals()` builds an independent, shallow snapshot of supported optimized
  function slots, including parameters and conditional local bindings.
- Bytearray `+` and `+=` accept numeric array buffers and append their packed
  platform-native bytes, with `+=` preserving receiver aliases.
- Bytearray slice augmented assignment captures the target and bounds before
  evaluating the RHS and writes back using the current buffer length.
- Bytearray membership accepts byte values and builtin buffer patterns,
  retaining Python argument errors and searching borrowed storage.
- Builtin `min()` and `max()` preserve the two-keyword limit and its
  validation order after evaluating all supplied argument expressions.
- Literal-key reads from a live `globals()` view use the typed binding slot
  of the single module and report missing keys as `KeyError`.
- The live module namespace reflects Python 3.14 annotation metadata
  presence and installs literal-exec metadata when that code runs.
- Fixed tuples of known builtin classes support membership checks using
  native class identities, including class objects returned by `type()`.
- Runtime writes and deletes of supported class property slots are visible to
  existing instances, with descriptor precedence and inherited fallback.
- Core heap operations compare fixed and runtime-length tuple keys
  lexicographically while keeping each original key.
- Fixed tuple heap keys can compare nested mutable lists and observe element
  effects before checking the current lengths and first differing values.
- Core heap operations preserve shared list key identity and use Python
  lexicographic ordering for supported element types.
- Core heap operations compare list keys containing floats with Python
  NaN identity shortcuts and lexicographic rules.
- A runtime-length tuple can be located in a fixed tuple by native
  cross-layout equality, including empty candidate containers.
- Sets and dictionaries that store fixed and runtime-length tuples use a
  shared canonical hash key layout for both. An equal insertion retains
  the first source key object.
- Fixed and runtime-length tuple keys probe the same typed dictionary hash
  table when their elements compare equal, preserving Python key handling.
- Class-body conditionals preserve ordinary class field publication,
  absent attributes and class-local fallback to module bindings.
- `bytearray.resize()` updates the original buffer in place, with zero-fill
  on growth, truncation on shrink and Python signed-size errors.
- Exhaustive native match statements exclude unreachable function
  fallthrough while preserving guard failure and capture bindings.
- `itertools.groupby()` checks constructor argument limits and the
  required iterable before unknown keyword names.
- Literal `if` conditions with a proved truth value omit unreachable control
  flow while retaining the original Python name-binding scope.
- Closed list allocations with no reachable element insertion skip the
  loop body while preserving evaluation of the iterable and the loop else.
  This includes minimum-cost flow over bundled ACL graphs without arcs.
- Proven nonempty native for-loop sources omit the zero-iteration edge
  from type inference while retaining reached exits and loop feedback.
- Mixed iterable and iterator sources select a concrete cursor at runtime
  while preserving existing iterator identity and consumption.
- Context managers preserve typed body returns through cleanup, separately
  from suppression of a possible body exception. Cleanup failures retain
  the body exception and any surrounding handler in traceback order.
Native source generator frames can define and call a local function. The
definition runs when execution reaches it, and calls share lexical cells
across suspension. Retaining arbitrary escaping callables still needs
a proved frame lifetime.

- Source generator returns preserve typed terminal values in the first
  `StopIteration`. Ordinary iteration consumes completion, and a genuine
  exception escaping the generator body retains PEP 479 behavior.
- Source generators can retain or yield generator-expression cursors when
  their lexical storage and cursor ownership are complete and acyclic.
- Literal string percent formatting supports named builtin dictionary
  lookups in directive order, including repeated keys.
- Positional percent formatting preserves the first reached conversion
  error and source display effects before later count errors.
- Literal integer percent directives support starred width and precision in
  text and numeric ASCII bytes templates, with CPython's operand order and
  integer range checks.
- Literal percent formatting accepts the Python-compatible single
  `h`, `l` and `L` length modifiers.
- Random sampling selects fixed tuple fields using the shared native
  index sampler, retaining the original selected objects.
- Builtin `map()` and `zip()` report an excessive keyword count before
  an unknown keyword or strict-value validation.
- Writable bytearray memoryviews preserve alias updates and guard
  buffer length changes until the last view is released.
- `bytearray.count()` applies the native nonoverlapping byte search to
  bounded integer and builtin buffer needles.
- Native bytes and bytearray decode support UTF-8 and strict ASCII
  and report the first invalid ASCII byte with Python diagnostics.
- Integral `Counter -=` updates the original dictionary, retaining
  insertion order and pruning nonpositive entries after subtraction.
- Native `heapq.merge()` lazily pulls sorted typed sources, preserving
  stable ties, reverse order and existing cursor positions.
Native `graphlib.TopologicalSorter(graph).static_order()` handles typed
dictionary graphs with list or tuple predecessor sequences, in insertion
order. The lazy cursor detects cycles when advanced. Incremental graph
operations and direct `CycleError` imports remain positioned diagnostics.

Native `itertools.tee` provides independent lazy branches of a typed
iterator. Each branch advances on demand. Splitting an existing branch
copies its position, and the lag buffer retains values still needed by a
live branch. Custom source iteration and count conversion remain
positioned diagnostics.

- Native `itertools.batched()` supports runtime batch sizes, lazy cursor
  pulls and strict handling of incomplete final batches.
- `statistics.median_low()` selects the original lower middle value using
  native stable sorting and raises the statistical error on empty input.
- Canonical `operator.matmul` and `operator.imatmul` use the same source
  matrix dispatch as `@` and `@=`, including when saved as callables.
- `operator.itemgetter` reports the original builtin sequence index error
  at the first failed lookup, including indexes wider than the host size.
- `operator.itemgetter` uses native integer-key lookup for ranges and
  typed dictionaries, including finite alternatives of both receiver kinds.
- `operator.attrgetter` traverses literal source attribute paths, and
  `operator.methodcaller` binds original methods with captured immutable arguments.
- `dict.update()` selects the correct acquisition and insertion rules when
  the source is a finite mapping-or-pair-iterable alternative.
- Mapping constructors and updates read canonical `NamedTuple` rows through
  their fixed tuple payload and check the row length before inserting it.
- Comprehensions and retained generator expressions can assign iteration
  items to indexed and attribute targets with the ordinary assignment order.
- Conditional expressions can carry compiler-known aliases into
  `typing.cast()`, retaining the condition and selected branch effects.
- Canonical `typing.TYPE_CHECKING` is available as a runtime boolean for
  direct imports and module attribute loads.
- Canonical `typing.NewType()` creates callable markers with their supported
  metadata and preserves the input object's identity through a marker call.
- Scalar slice assignment reads a captured RHS list after bound callbacks
  and before mutating the target, including when the lists alias.
- List slice `+=` extends the temporary slice with typed iterables and stores
  it back through the original captured receiver and bounds.
- `defaultdict` invokes ordinary source class factories through their
  captured zero-argument constructor binding on a missing-key lookup.
- Canonical `list.extend()` consumes an immediate generator expression in
  its current binding context and appends each value before the next pull.
- Lexical defaults can refer to a stable sibling function while preserving
  definition-time lookup errors and the sibling's original closure.
- List and tuple ordering raises catchable `TypeError` for incompatible
  outer operands or the first incompatible pair the comparison reaches.
- Proved text and bytes aliases preserve object identity. Independent
  canonical input and UTF-8 output use CPython's singleton sharing rules.
- `is None` and `is not None` guards refine a private module slot on the
  selected branch, including when its value feeds unary arithmetic.
- Source constructors validate `__init__` results after initializer effects.
  A non-None result raises at the constructor call, and an explicit method
  call returns that result.
- Canonical `reversed()` reports invalid positional/keyword bindings after
  evaluating the supplied arguments, including through a saved alias.
- Sequence patterns use unpacked references across value-pattern callbacks.
  A wildcard star reads a needed index when its subpattern is reached.
- Dictionary `clear()` and `copy()` retain the original receiver and report
  direct and saved-method binding errors after argument evaluation.
- A source `NamedTuple` class publishes `_field_defaults` on demand as a
  typed dictionary initialized from previously evaluated defaults.
- A `NamedTuple` class field exposes its descriptor, and explicit `__get__`
  projects the recorded position from a compatible tuple.
- `Counter.most_common()` preserves the result or catchable `TypeError`
  of CPython's `heapq.nlargest` when the limit is a float.
- Reentering a once-created retained generator cursor with `next()` raises
  `ValueError: generator already executing` when the native call cycle is
  statically bounded by that cursor's running guard.
- A canonical `isinstance` guard narrows a finite module-body slot when its
  binding has no external writers. Mutating a narrowed list retains the
  original list handle, including a value returned by `dict.setdefault()`.
- `list(iter(source))` and `sorted(iter(source))` use the valid forward
  cursor's length hint and preserve catchable `TypeError` on a noniterable
  source alternative.
- The builtin `dict.setdefault()` contributes its possible default to
  dictionary value inference. Later mutations and loops over `dict.values()`
  retain the same typed row handles after extraction.
- `itertools.groupby()` and its group cursors support source key equality,
  including `__eq__`, truth conversion and the identity shortcut.
- `str` and `bytes` search methods can be saved with their receiver or called
  through the builtin class descriptor. Both use the direct search kernel.
- Builtin `str` padding and affix methods raise catchable argument-type
  errors, including when a valid type shares the same argument slot.
- Float results of supported canonical `math` calls can be used as mapping
  keys or in container comparisons. Distinct NaN results retain distinct
  identities, and aliases share the same identity.
- `pow()` accepts fixed tuples expanded with `*`. Their fields bind directly
  to the existing numeric operation after evaluating the original arguments.
- `Counter()` and `defaultdict()` raise catchable `TypeError` for excess
  positional arguments, preserving CPython's factory check for `defaultdict`.
- `dict()` and `defaultdict()` share the typed pair decoder with `dict.update()`.
  Lists and ranges can supply pairs, with original aliases and indexed length
  errors preserved.
- Dictionary item assignment and `set.add` with a proved builtin list key
  evaluate their operands and raise the unhashable-list `TypeError` before
  changing the container.
- `bytearray.replace(old, new[, count])` accepts supported builtin byte
  buffers and returns a new mutable buffer, including when no bytes change.
- The bundled key-free `SortedList` supports addition and repetition,
  including reflected forms. Augmented assignment updates the original
  object, so existing aliases observe the change.
- Ordinary `staticmethod` and `classmethod` members can be shadowed on an
  instance. Reads use its stored value before binding the class descriptor.
- `float.from_number()` and `complex.from_number()` accept builtin numbers and
  dispatch to supported source numeric slots. Text and bytes raise `TypeError`.
- Source subclasses can add literal `__slots__` or retain an instance
  dictionary while reading and writing their inherited slots.
- Reading `property.fget`, `fset` or `fdel` returns the stored callback or `None`.
  `property.__doc__` returns the explicit value or the sealed source getter's
  compiler-normalized docstring.

- `hash()` of int, bool, `None` and tuples of them; `math.sumprod`,
  `math.isclose`, `math.hypot`, `math.dist`, `math.ulp`, `math.remainder`, `math.fsum` over
  typed real iterables and `math.nextafter` with optional `steps`; `float.is_integer()`,
  `float.as_integer_ratio()`, `float.hex()`, `int.to_bytes()`,
  `int.from_bytes()`, `bytes.hex()`, `bytes.fromhex()`.
- Text: `str.maketrans`/`str.translate` with dictionary tables,
  `str.encode('ascii')` (strict), `str.expandtabs`, `str.isprintable`,
  `bytes.partition`/`rpartition`/`splitlines`; in Unicode mode `lower`,
  `upper`, `title`, `capitalize`, `swapcase` and `casefold` use the full
  Unicode 16.0.0 mappings and the final-sigma rule.
- Containers: `frozenset`, slice objects, `copy.copy`/`deepcopy` of dicts and
  sets, `set.difference`/`difference_update` with iterables and several
  operands, `reversed()` of dicts and their views, membership in dict views,
  `Counter.elements()` and unary `+`/`-` on `Counter`, `dict(obj)` through
  `keys()`/`__getitem__`, `int in bytes`, bytearray/array buffer comparison,
  concatenation and `array.frombytes` from buffers.
- Objects: direct calls of instances whose class defines `__call__`,
  `copy.copy` through `__copy__`, reflected operators of a right-hand proper
  subclass first.
- `copy.copy()` supports forward list iterators and `zip` cursors with
  CPython's respective position and input-sharing semantics.
- Explicit `list.index` bounds use Python's slice-index conversion. Float,
  complex, text, bytes, and `None` bounds raise the slice-index `TypeError`.
- Captured `list.__getitem__` methods retain their list. Supported non-index
  builtin arguments, including floats, raise the list-index `TypeError`.
- Direct `__format__()` calls on builtin int, bool, float and str use the
  existing format engine and preserve the method's argument errors.
- `tuple.index()` and `deque.index()` accept optional positional start and
  stop bounds and distinguish invalid bounds from a missing item.
- Source classes expose `__doc__`, `__bases__` and `__mro__` under static
  single inheritance.
- A starred sequence pattern captures fixed tuple slices as fresh mutable
  lists, including empty slices and slices with mixed element types.
- Direct and retained `__next__()` methods on native builtin iterators share
  the same cursor as `next()`, including exhaustion and signature errors.
- Direct imports of `sys.getrecursionlimit` and `sys.setrecursionlimit`
  use the same per-process limit as calls through `sys`.
- Saved deque end operations retain their original queue. `deque.count`,
  `index`, and `remove` can invoke source equality with CPython's rules for
  mutation during comparison.
- Deque construction and reinitialization raise the original `TypeError` for
  a maxlen instance without `__index__`.
- Explicit builtin `__divmod__` calls use the receiver's numeric kernel and
  return `NotImplemented` when the other value does not match the slot.
- Module and instance `choice` select directly from a native `range`, with
  the same random draws and length checks as CPython.
- `random.Random`: `triangular`, `randbytes`, `getstate`/`setstate`, and seeds
  from str/bytes (versions 1 and 2) and float.
- Numeric random seeds admit builtin container version arguments because their
  comparison with the version integers has no side effects.
- `sum()` follows `builtin_sum_impl` (C long accumulator, compensated floats,
  generic fallback) for lists, iterables and generator expressions; sorts whose
  comparisons can raise use CPython's listsort, so partial states match.
- `callable()`; `math.fma`, `math.frexp`, `math.ldexp`, `math.modf`, and
  `math.gamma`/`math.lgamma` (a port of CPython's own Lanczos implementation);
  `time.process_time`/`process_time_ns`; `itertools.cycle`.
- `time.get_clock_info` supports clock name validation and reads of
  `monotonic` and `adjustable`. Implementation labels and clock resolutions
  remain target-specific and unsupported. `time.gmtime` exposes the UTC
  calendar fields, `tm_zone` and `tm_gmtoff`, with integral or fractional
  epoch seconds and the current time for omitted or `None` timestamps.
  Timestamp and calendar overflow follow the 64-bit Linux CPython oracle.
  Tuple behavior and mutable metadata objects remain unsupported.
- Formatting: 3.14 fractional grouping (`'{:,._f}'`), grouping/type conflicts
  checked before type-specific errors, `bool` named in integer format errors,
  `%e`/`%f`/`%g` on integers, `bytes % values` with ASCII templates and
  numeric directives, and literal `str.format_map` over dicts and Counters.
- Containers: PEP 584 `dict | dict` and `|=` (a defaultdict operand supplies
  the factory), `Counter` rich comparisons with missing counts as zero, dict
  view comparisons (set-like keys/items, identity for values), deque `+`,
  `*` and in-place `*=`, `array.array` deletion, `count`, `index`, `remove`,
  `insert`, `buffer_info` and rich comparisons, list slices whose bounds may be
  `None`, and bytes `center`/`ljust`/`rjust`/`zfill`/`removeprefix`/
  `removesuffix`/`translate(None, delete)`. `os.write` accepts bytearrays.
- Backend selection: a program the direct scalar lowering rejects is retried
  on the general class-frame path; the direct diagnostic is reported only when
  both fail.
- Control flow: a bare `raise` inside an `except` clause re-raises the caught
  exception; `raise X from Y` and `from None` set the cause and suppress the
  context; assertion messages may be source instances; `print(file=obj)`
  calls the object's `write` (and `flush`) methods. Source exception classes
  may subclass `StopIteration`; such exceptions end `for` loops over a source
  `__next__`, and `next(obj[, default])` calls a source `__next__` directly.
- Keys: complex dictionary/set keys (equal to int/float keys when the
  imaginary part is zero); keys that mix numbers, str, bytes, `None` and tuples
  of different lengths; `collections.defaultdict.fromkeys`.
- Mappings: `del d.default_factory` stores `None`; explicit
  `Counter.__missing__` and `defaultdict.__missing__` calls.
- Lists: `count`, `index`, `remove`, `in` and `==`/`!=` call a source `__eq__`
  over the live list with CPython's identity shortcut and operand order.
- `atexit`: callbacks may be bound methods of objects with a custom `__repr__`
  (called only for the error report) or `sys.stdout`/`sys.stderr` methods, and
  may retain iterators, dicts and sets as arguments. `divmod` of floats keeps
  float-identity semantics inside float-keyed containers.
- Numbers: complex `*` and `/` (`_Py_c_prod`/`_Py_c_quot` and the 3.14
  mixed-mode real/complex rules), `sum()` over complex items and starts and
  with a `bool` start over floats, `math.prod` with float items or start,
  BigInt/float `divmod`, `cmath.phase`, `operator.index`.
- Types: `issubclass` over builtin, exception and single-inheritance source
  classes; `type()` of map/zip/filter/enumerate and list/tuple/bytes/dict/set
  iterators; `__module__` of source functions.
- Truth tests: `all`, `any`, `filter` and a `with` statement's `__exit__`
  result call a source `__bool__`/`__len__`.
- Text: `bytes.decode` with literal UTF-8 names and the `strict`, `replace`
  and `ignore` handlers, positionally or by keyword.
- Modules: a module that defines `__getattr__` still exports the names it
  always binds.

Bound binary special methods of integers (`bit.__and__`, `n.__rsub__` and
the other arithmetic, shift and bitwise forms) are stored values. A call
with one integer argument is the corresponding operator; a non-integer
argument (NotImplemented) receives a positioned diagnostic. A runtime-length
tuple's bound `__getitem__` indexes the tuple with tuple index errors.

Direct `sys.stdout.writelines` and `sys.stderr.writelines` calls write each
item of any iterable through `write()`, so items before a non-string item
stay written. `raise SystemExit` and `raise SystemExit(code)` of the builtin
class terminate like `sys.exit(code)`. A repeated plain `import sys` after
other statements rebinds the same module.

`yield from` delegates to source generators, generator expressions and
builtin iterators as well as lists. A delegate with `finally` blocks, and a
generator delegate of a generator that is thrown into or closed, receive a
positioned diagnostic, as does a recursive generator (unbounded recursive
resume). Source generators accept `del` of items, slices and attributes.

`@dataclass(slots=True)` is accepted. Attribute creation outside the fields
and `__dict__`, `__slots__`, `__weakref__`, `vars`, `setattr`, `delattr`
and `__getstate__` reflection receive a positioned diagnostic.

Calls with one starred argument: `complex(*values)` exhausts the iterable,
then binds zero to two numbers; `itertools.chain(*values)` snapshots the
expanded argument at the call. Starred items in list displays accept any
iterator, iterable or generator.

`set.isdisjoint` and `set.union` accept dictionaries and other iterables;
`isdisjoint` stops at the first member and raises the unhashable-key error.
`bytearray.find`, `rfind`, `index` and `rindex` share the bytes search.
`random.choice` accepts `str` and `bytes`. `Counter += mapping` updates in
place and keeps positive counts. `tuple.count` and `tuple.index` accept a
union of tuple layouts. A list store through a stored slice object uses
slice assignment. Comprehensions iterate runtime-length tuples.

`functools.cache` and `lru_cache` accept results that are unions or
optionals of immutable scalars, runtime-length tuple keys of exact scalars,
and builtin list results, which every hit shares. Dictionary and set
results keep the positioned diagnostic.

`bytes(iterable)` consumes any iterator or generator of builtin integers.
`bytes`/`bytearray` `in` a `bytes` value searches for a contiguous
subsequence. `bytearray(str, encoding[, errors])` accepts a literal UTF-8 or
ASCII codec name with strict errors. `bytearray` also provides
`ljust`/`rjust`/`center`/`zfill`/`removeprefix`/`removesuffix`, which return new
bytearrays. A `memoryview` of a bytearray is iterable, and each step checks that
the view was not released. `int.from_bytes` accepts a bytearray.

`Fraction` values are ordered in bisection and inside tuples. The real
functions of `math` convert them with `__float__`; `floor`, `ceil` and `trunc`
stay exact. `sum` adds them from its integer start. `sum` also concatenates
tuples onto a tuple start, adds int-or-None items (raising at a `None`), and
sums fixed float tuples. `math.sumprod` over mixed int and float items follows
CPython's int, float and generic paths per pair. `math.dist` accepts
variable-length tuple and list points.

`int.__add__` and the other int binary slot wrappers, `str.split`/`rsplit`
and `bytes.split`/`rsplit` descriptors, bound `dict.__contains__`, the
`operator` comparison functions (`lt`, `le`, `eq`, `ne`, `gt`, `ge`, `is_`,
`is_not`, `contains`) and `methodcaller`/`attrgetter` over builtin int, str
and bytes receivers are all callable values. `functools.partial` may capture a
list or dict of immutable values. `bit_count`/`bit_length` on an int-or-float
value raise AttributeError for the float alternative.

Set and tuple displays accept starred operands. Fixed tuples splice into a
fixed tuple; other iterables give a variable-length tuple. A never-filled empty
list contributes no element type (its element is the empty type), so it joins
other lists without inventing an `int` alternative. `set.difference` accepts a
union of same-layout set receivers. Dataclass fields accept
`field(default_factory=set)` and `field(default_factory=dict)`. `next(sys.stdin)`
and `next(sys.stdin.buffer)` read one line and raise StopIteration at end of
file. Source generators may keep `itertools` `repeat`, `chain`, `islice`,
`pairwise` and `cycle` cursors across a yield.

## Retained internal runtime implementation

The following inventory describes code and regression coverage retained for
the rewrite. These tables are not a claim that the strict public converter
currently accepts every listed feature. Existing acceptance tests remain in
place, and full-suite/CI success must be restored through direct implementation.

### Language and runtime features

| Category | Retained internal implementation |
|---|---|
| Values | `None`, `bool`, integers in the selected mode, `float`, `complex`, `str`, `bytes`, `bytearray`, `memoryview`, `list`, `tuple`, `dict`, `set`, `frozenset`, `slice`, `range`, live dictionary views and `mappingproxy`, GenericAlias, union types, Template, Interpolation |
| Variables | Type changes, shared references, chained and unpacking assignments, `global`/`nonlocal`, unbound-name errors |
| Control flow | `if`, `while`, `for`, `break`/`continue`, loop `else`, short-circuit operators, chained comparisons |
| Functions | Defaults, positional-only and keyword-only arguments, variadic arguments, recursion, lambdas, closures with shared writable `cell_contents`, read-only `__closure__`, type parameters with lazy bounds and defaults |
| Container expressions | Comprehensions, generator expressions, unpacking, negative indices, slicing |
| Exceptions | `raise`, `except`, `except*`, exception-group splitting and merging, `else`, `finally`, `assert`, original `args`, cause/context/notes, exception-target cleanup, source information in tracebacks |
| Classes | Inheritance, C3 MRO, descriptors, `property`, `staticmethod`/`classmethod`, `super`, metaclasses, `__slots__`, subclasses of `list`/`tuple`/`dict`/`set`/`frozenset`/`str`/`bytes`/`bytearray`/`int`/`float`/`complex` |
| Comprehensions | List/set/dict expressions execute in the enclosing frame with isolated iteration bindings and fresh local snapshots; generators and class-visible annotation comprehensions retain separate frames |
| Namespaces | `__prepare__` returning custom mappings, private names, Unicode NFKC identifiers, ordinary module/builtin dictionaries with arbitrary hashable keys and string-subclass lookup protocols, dictionary insertion order, separate internal temporaries, Python 3.14 function-local snapshots including free variables |
| Other constructs | `with`, generator `send`/`throw`/`close` and `yield from`, f-strings, t-strings, `match`/`case` |
| Dynamic execution | `compile`/`eval`/`exec`, `compile(optimize=0/1/2)`, calls between static and dynamic code, lazy annotations and `type` statements, all known `__future__` features and flag inheritance |
| Memory | Object identity, cyclic references, mark-and-sweep GC rooted in frames and temporary values, `__del__` and resurrection |

Ordinary function recursion, including calls through `cache` and `lru_cache`, uses heap-allocated frames.
Direct value protocols, `print`, iteration, `map`/`filter`/`zip`, itertools consumers,
container construction and lookup, sorting, `min`/`max`, `functools.reduce`, and Python class
creation callbacks use caller-owned
heap continuations, together with selected descriptor binding, subscription, attribute access,
unary/binary operators, and rich comparisons.
Return validation runs after the Python callback has returned, in its caller's exception scope.
Some internal built-in callback paths still reenter through Rust calls and need further continuation adapters.

Functions retain shared cells for their free variables without retaining unrelated enclosing locals.
Acyclic captured buffer exports can be released with automatic cyclic GC disabled;
recursive cell cycles remain exported until collection. Class annotation dictionary
and conditional annotation cells share the public closure-cell storage.

Heap classes retain stable `__mro__` and `__bases__` tuple identities, including
their MRO ownership cycles. Custom metaclass MRO binding and result iteration,
class bodies and cells, namespace copies, slot iterables, generic parameter
collection, `__set_name__`, `__init_subclass__`, and Python `__new__`/`__init__`
callbacks use caller-owned continuations. Class callbacks follow the configured
Python frame limit; native callback count at an error can differ from CPython.
MRO callbacks observe the previous cached tuple (or `None` during creation).

Changing `__bases__` validates physical layouts and updates descendants in
registration and depth-first order. Pending descendant snapshots stay alive
through callbacks and GC. Errors or discarded work restore owned updates while
preserving a later reentrant change and callback writes to instance slots.
Class allocation slots remain distinct from visible `__new__` attributes.
Native payloads omitted by a custom MRO remain owned without exposing removed
methods. Some native primitive conversion and buffer callbacks still require
additional continuation adapters.

`types.CellType` exposes its native class metadata, rich-comparison wrappers, and
writable `cell_contents` descriptor. Empty cells sort before filled cells; filled
cells delegate comparisons to their contents and preserve arbitrary rich results.
Cell descriptor callbacks use the same heap continuation queue as other code.

Sorting retains stable equal-key order, keeps the list temporarily empty during
callbacks, and restores it on errors. Mutations during sorting raise `ValueError`,
including an empty extension that reserves storage through a positive length hint.

`sys.setrecursionlimit` controls Python frame depth. Finite native list/tuple comparison nesting does not
consume that budget. Pending native protocol actions have a separate 64 MiB storage bound, counting
inline action records and boxed native operation records; exhaustion raises `RecursionError` in the caller.
Callback-free native comparison cycles can be detected earlier. Stateful callbacks retain their effects
and may terminate a cycle normally. The exact callback count at a recursion error need not match
CPython's adaptive opcode specialization or platform-specific C-stack guard.

The retained general backend generates Rust code bodies with shared value and
object helpers. It also contains instruction execution for runtime-compiled
source. The public converter does not call this backend on proof failure,
regardless of optimization settings. These retained mechanisms are not a
fallback option for unfinished direct lowering.

`frozenset` supports construction, hashing, iteration, membership, comparisons, read-only set methods,
mixed operations with `set`, subclasses, and GenericAlias.
Member hashes and the final frozenset hash are retained; operations that copy a set's contents reuse stored member hashes.

Standard input is read on demand. `input()` captures the current `sys.stdin`,
`sys.stdout`, and `sys.stderr` before callbacks; redirected prompt, flush, and
readline operations run through the caller's heap continuation. It preserves
nonterminal string/bytes results and strips one trailing LF. Terminal input
uses the native reader with encoding metadata and trailing CR/LF handling.
`print(..., flush=True)` and explicit standard-stream flushes are observable before input EOF.
Text and binary input share a buffered raw reader, with decoded look-ahead retained for text reads.
Standard input uses the existing strict UTF-8 policy and preserves CR bytes in LF-terminated lines.

`bytearray` provides mutable binary storage and its public construction, search,
ASCII transformation, translation, and mutation methods. `memoryview` retains
shared storage through slices, native scalar casts, shapes, strides, read-only
views, context managers, and explicit release. Active exports prevent resizing;
Python `__buffer__` and `__release_buffer__` methods participate in the same GC
roots and lease lifecycle. Cyclic exporters remain pinned until collected.

Native file I/O supports `open`, `io.FileIO`, `io.BufferedReader`,
`io.BufferedWriter`, `io.BufferedRandom`, and `io.TextIOWrapper` with stable
`raw`/`buffer` identities, context managers, iteration, close/detach, checked
seek/truncate, and directional buffering. Files accept path-like objects;
64-bit Unix descriptors support `closefd` and checked alias closure. Binary
`write`, `readinto`, and `readinto1` use contiguous buffer exports, including
Python exporters, typed views, and writable multidimensional views. Export
leases remain live through the I/O operation and release callbacks. Text
files support UTF-8, ASCII, Latin-1, newline translation, `reconfigure`, and
opaque seek cookies that restore pending decoder and newline state.
Descriptor/opener behavior is currently verified on 64-bit Linux.

Unicode `str` `%` formatting supports mapping keys, flags, dynamic width and
precision, numeric conversions, `s`/`r`/`a`, and Unicode characters. String
precision and width count Unicode characters. Python conversion and mapping
callbacks use caller-owned heap continuations. Displaying a float with `%d`
uses exact internal truncation, independently of the selected user integer width.
Unpaired surrogate character results remain explicitly unsupported.

Binary `%` formatting supports bytes, bytearray, mapping keys, flags, dynamic
width and precision, integer and float conversions, and bytes/repr protocols.
Formatting keeps a bytearray format exported while callbacks run; equal-length
changes affect later directives, and an attempted resize raises `BufferError`.

Set iteration order is not guaranteed to match CPython's internal hash-table order.

Python 3.14 patch releases differ in a few observable metadata details. Fixed,
trusted probes select the converter host's t-string expression whitespace,
annotation-function qualified names, and ExceptionGroup representation behavior.
The generated runtime embeds that profile and uses it for dynamic compilation
as well as ordinary source. Input programs are not executed by these probes.

Non-raw string literals, f-strings, and t-strings support Unicode 16.0 character names
and all 477 formal name aliases in `\N{name}` escapes, including Hangul and algorithmic names.
Named character sequences are not accepted in literal escapes, matching Python.
Raw strings and bytes literals retain their normal escape behavior.

## Standard modules

Supported frozen modules use their native adapters. A frozen module without
an adapter produces a diagnostic at the import. With frozen modules disabled
in CPython, ordinary source-path precedence applies.

| Module | Scope |
|---|---|
| `math` | All Python 3.14 public functions and `pi`/`e`/`tau`/`inf`/`nan` |
| `heapq` | CPython's pure-Python implementation, including the public max-heap APIs |
| `bisect` | CPython's pure-Python implementation, including `key` and `lo`/`hi` |
| `itertools` | Public APIs with lazy execution, including infinite iterators, `tee`, and `groupby` |
| `functools` | Public APIs, including `cache`/`lru_cache`, `partial`, decorators, dispatch, and `cached_property` |
| `collections` | `deque`, `defaultdict`, `Counter`, `namedtuple`, `OrderedDict` |
| `sys` | Standard streams, `argv`, `exit`, recursion limits, `exception`/`exc_info` |
| `gc` | Runtime GC controls, including `collect` |

The floating-point special functions in `math` undergo accuracy tests,
but are not guaranteed to match the operating system's or CPython's `libm` results bit for bit.

Bundled pure-Python modules must themselves use supported syntax, built-ins, and modules.
See [API_SUPPORT.md](API_SUPPORT.md) for individual API names.

## Known limitations

- `async`/`await` are unsupported.
- Some basic-value behavior, including unpaired Unicode surrogates, remains unsupported.
- File I/O still lacks Python-defined raw/buffer adapters, in-memory `io` streams, nonblocking descriptor semantics, and complete native I/O subclass/descriptor APIs.
- Encoding conversion covers UTF-8, ASCII, and Latin-1, with limitations on supported `errors` modes. String subclasses use the same decoding and buffer rules as `str`, including explicit `str.__new__` calls.
- Runtime syntax validation and instruction generation use the syntax tree from a PEG generated from the official grammar. Execution of some syntax, including async constructs, remains unsupported.
- Not all `annotationlib` formats or `typing` APIs are implemented. TypeVar, ParamSpec, TypeVarTuple, type aliases, GenericAlias parameter substitution, and union types are provided.
- AST input/output for `compile()`, top-level await, and incomplete-input flags are unsupported.
- Imports whose names are determined at runtime, external C extensions, networking, threads, `asyncio`, and CPython-specific internal APIs are out of scope.
- Unlisted standard-module APIs, including `inspect`, `pickle`, and `weakref`, are not provided.
- In one CPython 3.14.4 bug case, a captured comprehension iteration variable shadows a free variable of the enclosing function and the interpreter retains the new cell. Generated code instead restores the original enclosing cell as [PEP 709](https://peps.python.org/pep-0709/) specifies. AST and dynamic compilation agree on that restoration.
- Invalid stale text-decoder snapshots raise `OSError` before changing the stream. CPython 3.14.4 can access beyond an empty snapshot after a seek/iteration/flush sequence; its unstable release-build results are not reproduced.
- A traceback's `tb_frame` is a snapshot containing source information. It does not expose live-frame manipulation or CPython bytecode offsets.
- Direct generation for dynamic functions and classes is unfinished. The public API reports `E006` instead of selecting the retained runtime.
- Superseded container storage in native code can remain until the enclosing Rust scope ends. Peak memory may exceed that of the equivalent Python program.

Unsupported syntax and modules produce transpilation diagnostics.
Unsupported dynamic operations produce runtime exceptions with original source locations.

## Integer modes

`i64` and `i128` normalize integer values and arithmetic results to the selected width.
For example, `2**63` is `-2**63` in `i64` mode.
This overflow behavior differs from CPython's arbitrary-precision integers.
BigInt mode uses arbitrary-precision integers.

Negative `//` and `%`, modular powers with negative exponents, negative bitwise operations,
large shifts, and comparisons between integers and floats have dedicated handling.
Lengths, indices, allocation sizes, and range progression are checked separately from user integer arithmetic.
Opaque text seek cookies preserve their complete structural decoder state in every integer mode.
Arithmetic or explicit integer conversion applied to a cookie still follows the selected integer normalization policy.

Integers provide `to_bytes`, `from_bytes`, `as_integer_ratio`, and `is_integer`.
Floating-point values provide `hex`, `fromhex`, `from_number`, `as_integer_ratio`, and `is_integer`.
Integer results from these methods follow the selected integer normalization policy;
internal calculations for binary64 conversion retain the precision needed for correct rounding.
Float floor division, remainder, and `divmod` share sign and quotient correction,
including signed zero and values close to an integral quotient.

Existing code objects can be executed with `exec(code, globals, locals, closure=cells)`.
The exact tuple of cells must match `co_freevars`; `eval` rejects code with free variables.
`types.CellType`, `types.FunctionType`, and `types.LambdaType` support constructing shared closures.
Replacing `function.__code__` checks the free-variable count and preserves closure cells by position.

Canonical `itertools.repeat`, `chain`, `islice`, and `pairwise` now use typed
shared cursor states in every integer mode. Construction/evaluation order,
partial consumption, source mutations and callback exhaustion are preserved.
These adapters compose with `map`, `filter`, `zip`, list/comprehension collectors
and ordinary loops without materializing intermediate lists. Custom iterator
protocols and the remaining itertools APIs still need direct adapters.
Calling `__length_hint__()` on a repeat cursor reads its current shared count,
or raises `TypeError` if the cursor is unbounded.

`itertools.accumulate` also supports ordinary prefix addition and captured binary
callbacks, optional initial values, partial consumption and shared payloads.
Default addition uses the common value-operator planner, including boolean
first-value identity, strings and shared lists. Transient source/callback
`StopIteration` ends one pull without permanently exhausting its source.


`itertools.combinations`, `permutations`, and `combinations_with_replacement`
share the concrete eager pool collector with `product`. Their outputs remain
lazy, retaining input item references and independent iterator progress through
aliases. Explicit small literal ranks use native Rust tuple fields; dynamic
ranks use typed immutable tuple storage, including checked loop unpacking.
Positional/keyword binding, nullable permutation rank, boolean ranks, negative
ranks, checked allocation sizes, source exhaustion and original error frames
follow each API's Python ordering. Ordinary generator expressions can fill
proved eager iterable parameters, including canonical keyword calls, without
an intermediate list. General stored generators and user `__index__` protocols
remain unfinished.

Typed frame loops can consume heterogeneous immutable tuples through the same
registered source cursor used by other containers. Their element families can
contain captured callables or concrete iterators; `next` dispatches finite
iterator alternatives while retaining source callback effects. Invalid
noniterator alternatives raise their runtime `TypeError` at the call site.

Shared deque handles support `rotate`, `reverse`, and registered reverse cursors.
The same reverse-source registry accepts native list/tuple/string/bytes/range
values and finite alternatives of those families; it does not use a VM or create
a temporary list for reversal. Forward and reverse deque cursor exhaustion rules
are intentionally distinct. Ordinary immediate reverse streams retain their
existing direct lowering. Custom reverse/index protocols require additional
native adapters and produce positioned diagnostics.


`functools.reduce` uses typed source cursors and direct callback invocations.
It supports captured functions, lambdas, bound methods and registered builtin
members, optional positional or Python 3.14 keyword `initial`, shared mutable
accumulators, direct generator sinks, source mutation and partial consumption.
Source `StopIteration` finishes collection; a callback's `StopIteration`
propagates, while a generator body's `StopIteration` becomes `RuntimeError`.
Fresh literal source cardinalities can prove that no callback runs, or that
only the initial seed reaches a single callback, without changing evaluation
order. Generic closed accumulator families retain subsequent type changes.

Source-function return summaries use normalized control-flow returns and
official lexical owners. Proved formal/literal result dependencies retain
per-call families while the original function executes through its normal ABI.
Rebound, deleted or captured formals do not get an alias proof. Container fields
remain shared and reflect mutation through aliases, callbacks and defaults.
Other unresolved predicates retain conservative result unions; unsupported
member operations on those unions still produce positioned diagnostics.
Reached container formals with local binding changes select typed frames before
lowering; shadowed, copied, scalar-only and unreached bindings keep their
existing selection behavior.

BigInt integral true division now shares the existing exact integer-ratio
rounding kernel across direct scalar and frame operations, including overflow,
subnormal rounding, signed zero and zero denominators. This is not general
mixed BigInt/binary64 arithmetic support.

BigInt mode supports native binary64 arithmetic for builtin int/bool/float
operands, including finite alternatives, NaN, infinities, signed zero,
subnormals and Python division errors. Mixed integral operands are rounded
once through `Int.ratio(1)` and reject conversion overflow. Both operand
expressions evaluate before primitive numeric conversion begins. Integral
true division keeps its existing exact-ratio implementation, while otherwise
integral programs keep their static selection. Floating powers use the finite
real/complex adapter described above; custom numeric conversion protocols remain
separate adapters.

Canonical `math.isnan`, `isinf` and `isfinite` return native booleans for
captured builtin numeric arguments, including closed numeric unions and
identity-aware floating values. Integer arguments undergo checked conversion
to binary64; a BigInt too large for that conversion raises `OverflowError`.
The predicates preserve positional binding errors, argument effects and
captured callable identities. Closed builtin nonnumbers raise `TypeError`;
custom `__float__` or `__index__` conversion protocols retain positioned
diagnostics. Scalar paths whose raw mutable container representation lacks
its real-number rejection adapter also retain a positioned diagnostic.
These observers do not establish any compiler finite/non-NaN
property for later operations.

Canonical `math.sqrt`, `floor`, `ceil` and `trunc` use shared typed numeric
adapters on ordinary and frame paths, including imported/captured aliases and
finite callable alternatives. Floor/ceil/trunc preserve builtin integral
values exactly and normalize float-to-integer results in the selected integer
mode. Sqrt converts integrals once, using fallible exact `Int.ratio(1)` for
BigInt, then applies native binary64 square root. Signed zero, NaN, infinities,
negative-input diagnostics, binding errors and closed nonnumeric type errors
retain Python 3.14 behavior and source frames. Simple fixed-width calls and
integral BigInt rounding retain static selection; BigInt float results use
typed frames selected before generation. Custom `__floor__`, `__ceil__`,
`__trunc__`, `__float__` and index protocols are not simulated. Ordinary module
support emits reached math kernels across function specializations, including
when unused-code pruning is disabled.

Admitted math namespaces preserve proved member rebinding through shared
module cells. Captured old callables retain their identity, functions read
the current member, and argument callbacks cannot replace the callee already
captured for the current call.

Canonical `math.log`, `log2` and `log10` return binary64 values for builtin
int/bool/float arguments and captured callable alternatives. Integral zero or
negative arguments keep the integer-domain diagnostic, while floating domain
errors include round-trip values such as negative zero. NaN, infinity, tiny
positive floats and log-base zero division retain Python behavior.

Positive BigInt values beyond binary64 range use an exact ratio against a
power of two to obtain a rounded mantissa and exponent, including carry at
the upper mantissa boundary. The logarithm identity combines native mantissa
and exponent terms; guaranteed-overflow direct conversion is skipped above
1024 bits. Both source arguments evaluate before conversion, then the value
logarithm precedes optional-base conversion and division. Custom numeric
conversion protocols remain positioned unsupported diagnostics.

Canonical `typing` annotation aliases may be imported without using annotations
for inference. Their initialized binding presence is retained; runtime alias
object operations remain positioned diagnostics. Linked compiler-feature
exports retain the same unobserved-symbol behavior. `typing.cast` evaluates
its arguments normally and returns the original value, without conversion or
copying mutable payloads. Import binding presence is updated after each actual
linked import, including `globals()` membership observations.

Unobserved type metadata passed to the captured canonical `typing.cast` `typ`
parameter supports nested subscriptions of canonical `typing` aliases and
builtin generic classes. Builtin type objects, ordinary source class objects,
fixed type-parameter tuples, closed literal parameters and callable parameter
lists use dedicated compiler-symbol carriers. Assignments, source-function
argument/return transport and aliases retain their actual evaluation order;
`cast` returns its `val` without deriving or changing its type from `typ`.
Constructor arity, type-argument validation and closed forward-reference syntax
errors follow the host Python 3.14 `typing` implementation after evaluating the
original receiver and index expressions. No source expression is executed by
the converter. Dynamic scalar parameters, arbitrary mutable parameter packs,
custom metadata hashing/equality, metadata warnings, and general observation
of metadata objects remain positioned diagnostics. Printing, truth tests,
comparison, exposed metadata attributes and calling these compiler symbols do
not silently produce Python `None` or runtime metadata objects.

Canonical `typing.TypeVar` constructors at proved single-execution module
sites support closed arguments through dedicated metadata carriers. Separate
same-name variables retain distinct identities during type-parameter validation;
argument expressions and constructor errors keep their Python order. Runtime
metadata observation, repeated factories, expanded/implicit factory calls, and
imports that may retry an initializer remain explicit unsupported protocols.

Canonical class declarations based on `typing.NamedTuple` use typed tuple
payloads with nominal record metadata. Nested declarations, captured factory
aliases, positional/keyword construction, trailing defaults, field reads,
`_fields`, repr, tuple equality/order, unpacking and iteration are supported.
Field annotations do not coerce values. Generic aliases and union expressions
composed of canonical builtin types are checked as metadata during
conversion. Mutable field/default payloads retain
their shared handles. A class exposes an insertion-ordered `_field_defaults`
dictionary, including an empty dictionary for a class without defaults.
Mutating an object in the dictionary also mutates the original default,
while replacing a dictionary entry leaves the constructor's default unchanged.
Constant fixed-layout slices and `tuple(record)` produce
plain tuples. Constructors retain Python argument/default evaluation order and
argument-binding errors.

Finite NamedTuple alternatives support reads of fields declared on every
possible record. A read selects the field position of the actual record
and preserves aliases to mutable field values. A `None` alternative raises
`AttributeError`. Fields missing from an alternative record remain positioned
diagnostics.

Functional `NamedTuple(...)` factories, user-defined record methods, observable
annotation evaluation, record identity, field descriptor mutation, dynamically
sized fixed-tuple slices and expanded record construction remain positioned
unsupported diagnostics. Heterogeneous named/plain tuple dictionary-key storage
also remains unsupported; ordinary compatible record keys use structural tuple
hashing and equality. This support does not replace imported Python algorithms
with prewritten implementations.

Canonical `typing.TypedDict` class declarations lower their constructors
to the builtin dictionary path, with ordinary mapping inputs and explicit
keywords. Supported declarations use annotation-only fields, a literal
`total` flag and single-base TypedDict inheritance. Runtime metadata and
functional `TypedDict(...)` factories receive positioned diagnostics.

Canonical `float` construction shares one typed conversion adapter across
ordinary numeric code, saved builtin aliases, callbacks and linked frames.
Omitted arguments produce positive zero; existing binary64 values retain their
bits, including signed zero and nonfinite values. Fixed integers convert to
binary64 directly; BigInt uses the exact `Int.ratio(1)` rounding path and reports
`OverflowError: int too large to convert to float` instead of silent infinity.
The ASCII parser validates signs, decimal/exponent syntax, separators and
special values without a character vector or Unicode tables. Normal numeric
text needs no normalization allocation. Unicode text uses the existing pinned
decimal-digit parser; bytes always retain ASCII whitespace/digit rules.
Invalid conversion errors include the original repr, and builtin call binding
preserves argument effects before errors. Unimplemented custom numeric methods
remain explicit diagnostics. Other `math` APIs are independent capabilities.

Linked native instances support `isinstance(value, source_class)` through their
captured class-definition references. Saved class/builtin aliases, finite class
arguments and nested classinfo tuples preserve short-circuit behavior, including
invalid later members. Matching uses actual class-object identity, including
same-named classes from different modules. Source inheritance and metaclass
instance-check protocols still require their own registered adapters. This does
not implement finite class-constructor unions or new class-object admission.

Canonical `string.Template` supports named and braced placeholders, escaped
dollars, missing values and malformed-placeholder errors with typed keyword
values. `string.Formatter.format` supports original literal root fields and
format specifications. Positional Template mappings and other Formatter
methods retain positioned diagnostics.

A retained `cmp_to_key` factory can be called directly. Its typed wrappers
expose `.obj` and provide the six rich comparisons. `min` and `max` can
compare the original inputs without allocating a wrapper for each item.
Heap selection with native cursors or immediate generators likewise stores
the original candidates, preserving CPython comparator order and stability.
Mutable wrapper attributes and repeated source-defined iterator lookup remain positioned.

`functools.cmp_to_key` retains its captured comparator for ordinary `sorted`
and `list.sort` keys. Each comparison enters the original compiled function
with the actual shared element handles and tests its result against zero.
Source-object results use their rich comparison with zero, and the sorter
observes the comparison result through Python truth conversion.
The native fallible Powersort kernel follows CPython 3.14.4's run detection,
binary insertion, galloping and stable merge schedule. Reverse sorting keeps
tie stability. A failed in-place sort restores the same partial permutation
before propagating its original callback exception and user source frames;
callbacks observe the temporarily detached list just as in Python.

Factories preserve capture order, alias identity and closure ownership. Empty
or single-item inputs do not invoke the comparator. Recursive comparator
functions use the existing compiled future ABI, with no Python operation
interpreter. The retained CPython-derived kernel carries its required PSF
notice only when generated output actually contains it.

Typed frame sequences support list, text, bytes and homogeneous runtime-tuple
slices, including negative strides, omitted bounds and arbitrary BigInt bounds.
The owner and bound expressions are evaluated once in Python order; builtin
bound conversion and errors follow that evaluation. List slicing allocates a
new outer list while retaining referenced mutable elements. Finite sequence and
bound alternatives use concrete Rust projections. ASCII text slices use byte
indices, Unicode text slices use cached codepoint offsets, and unused slice
helpers are omitted. User `__index__` and `__getitem__` slice protocols and fixed
heterogeneous-tuple slicing remain positioned capability diagnostics. Pending
index types are deferred until the type-analysis fixed point is reached.

Canonical `@staticmethod` decorators retain the original source function:
class and instance reads supply no implicit receiver and preserve function
identity, defaults, arguments and exception frames. Decorator aliases/calls are
admitted only when their captured value proves the canonical builtin identity.
Descriptor resolution participates in the type-analysis fixed point before any
receiver is seeded. Plain zero-argument class-body functions can also execute
without an invented receiver. Ambiguous decorator identities, raw descriptor
values and descriptor replacement remain explicit capability diagnostics.

Canonical `@classmethod` decorators use the shared typed class namespace. The
decorator can be captured through a builtin alias or a source call only when its
resolved value is exactly the canonical builtin. Decorator expressions execute
before default expressions. Class and instance attribute reads create fresh
bound method objects retaining the actual class reference and the stored source
function; saved methods preserve that class after name rebinding. Fixed,
positional-only, keyword-only and variadic positional signatures, callback
passing and positional expansion use the shared native call binder. Bound method
identity and equality follow the retained function and class identities.

Arbitrary decorator replacement, stacked descriptor composition, raw class-body
`classmethod` descriptor values, classmethod constructor overrides and mutable
method-slot replacement remain positioned conversion errors. Inheritance,
metaclass and descriptor metadata support is not implied by this subset.

Source context managers with ordinary `__enter__` and `__exit__` methods use
retained type-level method lookup and typed cleanup regions. Normal exits,
exceptions, `return`, `break` and `continue` run cleanup once; nested managers
unwind in reverse order. A truthy cleanup result suppresses body errors, and
cleanup errors preserve the preceding exception chain and original source
frames. `as` target binding occurs inside the protected region, after entry.

Observed source `__exit__` arguments are `None` after normal completion and
carry actual native exception metadata on an error path. A reached handler can
inspect exception class identity and names, supported exception payloads, and
logical traceback `tb_lineno` and `tb_next`. Python frame objects and using
runtime exception classes as dynamic classinfo retain positioned diagnostics.
Unobserved arguments can still use the erasure path; the binding check covers
child closures, default expressions and lazy annotations.

A with item can select among a finite set of source manager classes. The
selected receiver and its exit method are captured before entry. A shared
typed body receives the entry result and dispatches cleanup to the selected
manager. Cleanup and truth-test failures preserve the pending exception.

The richer error context layout and rendering helpers are selected only for a
reached native `with` region. Programs without such a region retain their
ordinary error layout and generated source bytes.

Typed frame assignment supports extended starred unpacking with prefix,
remainder and trailing targets, using the original target AST. Canonical
`map(int, input().split())` creates the ordinary shared integer cursor for a
starred target; fixed-count eager unpacking remains available for fixed
targets. Existing iterator aliases share their consumed position. No stores
at one unpack level occur until that level has captured its items and passed
the size check. Nested targets then store in Python order. The fresh remainder
list uses its allocation's solved element representation, so later mutations
can widen its element kind without copying or retagging the source iterable.

Canonical `isinstance` guards refine finite local and module-body alternatives for builtin
types and plain source-class identities. Saved canonical predicates/types and
literal tuples of type names are supported; same-spelling user functions do
not receive builtin assumptions. Guard argument/callee evaluation remains in
source order. Analysis waits for unresolved producers before entering guarded
arms, and unreachable arms do not contribute false call/return/storage types.
Read-only captured bindings retain point types in their owning function while
their closure storage keeps the complete shared ABI. Descendant rebinding,
arbitrary classinfo expressions and externally visible module cells retain
conservative facts.
Loop joins still retain a possible zero-trip entry, so some post-loop operations
remain explicit capability diagnostics. Builtin `bytes` is also available as a
type-predicate object; its constructor protocol is a separate capability.

Comprehension and generator target adapters invoke that same unpack plan with
their own lexical binding/store callbacks. They retain outer-iterable capture,
ordered nested clauses and filters, local target lifetimes, late-bound closure
cells and generator error frames. No synthetic target or rewritten source is
used. Ordinary `for` targets share the assignment path as well.

Loop-executed nested function definitions use per-execution default data and
identity. The enclosing lexical binding retains the current data without an
environment pointer; captured function references carry both that data and
their lexical environment. This preserves saved old functions, escaped getters
of the current binding, mutable defaults, positional-only/keyword-only binding,
variadic arguments, late-bound body cells and `nonlocal` state. All explicit
defaults evaluate before the current function binding changes.

Default values remain explicit lifetime graph edges: a callable default can
capture the same owning environment and create a real cycle. Such unproved
cycles retain the existing positioned cycle-collection diagnostic. This does
not implement arbitrary function-object attributes, multiple distinct `def`
nodes for one lexical binding, or rebinding/deleting that binding.

Plain instance data attributes support finite owner alternatives, including
`None`, and distinct source-class instances can share a finite return/binding
representation. Each Rust branch uses the actual class layout and retains its
shared payloads. Missing builtin attributes produce their Python read/store
errors; an existing builtin attribute needs its registered descriptor adapter
and is diagnosed explicitly. Attribute assignment evaluates its RHS before
looking up the target owner. Augmented assignment retains its owner and reads
the old value before evaluating its RHS. Method/descriptor alternatives and
cycle-aware object lifetimes remain independent capabilities.

The canonical builtin `NotImplemented` has a distinct native singleton type.
Unmodified builtin reads, saved aliases, parameter/return values, mixed shared
containers, identity and display preserve that value separately from `None` and
function objects. Truth testing raises Python3.14's `TypeError` at the original
demand location, including deferred filter/any/all consumers and map strictness.
Fallible `print(flush=...)` conversion precedes output and separator validation;
cleanup-result truth errors retain the active body exception context.

Mutable builtin-singleton namespace fallback and `builtins.NotImplemented`
exports remain positioned conversion boundaries. This value carrier is a
prerequisite for source numeric/reflected operator dispatch. Programs without
singleton values omit its runtime declaration.


Native frame `for` and `while` loops support exhaustion `else` suites. Normal
exhaustion and `continue` enter the suite; a completed `break`, `return`, or an
unsuppressed exception skips it. Break edges join after the suite, preserving
zero-trip bindings and values assigned only by the suite. Inner loop suites
can transfer to the enclosing loop. Context-manager cleanup runs before a
pending transfer takes effect, including suppression of an error that replaced
a pending break. Literal true/false while conditions omit unreachable suites
without resolving their contents. These loops compile to typed Rust control
flow, without a bytecode interpreter or generic execution loop.

Method acquisition on finite plain-instance alternatives, including optional
receivers and multiple source classes, uses the same native bound-method carrier
as a single receiver. Lookup captures the original receiver once before call
arguments. Missing attributes on `None` and other closed receiver types raise
`AttributeError` at the attribute expression, before any arguments execute.
Saved aliases retain method identity, receiver mutation and shared return values;
each new attribute read creates a fresh method object. Calls retain ordinary
signature/default binding and can pass these methods to existing typed iterator
consumers. Mixed data/method attributes, builtin descriptor families and
nonfunction descriptors across finite receivers remain positioned capability
diagnostics.

Direct cycles among plain source-class instances use a native trial-deletion
collector when every field of the cyclic classes contains builtin scalar values,
`None`, direct instance handles, builtin lists or fixed tuples recursively containing these values
(including sealed native NamedTuple records), or finite alternatives of those
kinds. Numeric tuple fields add no object edges. Ordinary
source functions remain compiled Rust functions. Only eligible cyclic classes
register weak handles; programs with an acyclic class ownership type graph
receive no collector or changed scope storage. Collection counts each physical
field edge, including repeated handles inside tuples, treats external aliases and
borrowed nodes as roots, traces reachable nodes and clears unreachable optional
fields without invoking Python callbacks. Geometric collection thresholds avoid
repeated full scans while a live graph grows. Typed list adapters discover each
physical list allocation once before counting edges. Shared lists, repeated
elements, nested lists and roots retained outside their class owners preserve
their actual reference counts and aliases. List discovery is omitted when the
class graph has no list edges. Shared homogeneous tuple carriers, dictionaries,
sets, deques, callable- and
closure-mediated cycles, custom finalizers, weak references and resurrection
remain explicit unsupported protocols; this is not general arena/container GC.
Explicit `gc` module calls still require their own native module adapter.


Shared runtime tuples on typed frames support lexicographic `<`, `<=`, `>` and
`>=`, tuple membership, and stable sorting with proved identity-safe builtin
immutable elements. `min`/`max`, stored callbacks and tuple-producing sort keys
use the same captured-value protocols. Fixed/runtime tuple alternatives keep
their actual length, element comparison errors and first-candidate identity;
comparison does not re-evaluate operands or later chained-comparison values.
Floating NaN, custom element comparison and mutable element ordering still need
their own identity-aware adapters and retain positioned diagnostics.


Exact assignment unpacking of finite fixed-tuple alternatives on typed frames
retains each field's position and representation, including optional tuple
sources. Non-iterable and wrong-arity alternatives raise before storing any
target at that level; valid alternatives capture all members before ordered
target stores. Shared payloads keep their original handles. A temporary bottom
value from an as-yet-unsolved producer defers attribute analysis until the
shared fixed point; final protocol validation still applies. Mixed iterator
alternatives and extended starred targets retain their separate pull protocols.

Plain source classes support direct numeric special-method dispatch for binary,
reflected and augmented arithmetic, shifts, bitwise operations, unary `+`, `-`
and `~`, and the six rich comparisons. Calls retain the actual class namespace,
captured function defaults, original operands and shared mutable payloads.
`NotImplemented` advances to the next appropriate slot; equal arithmetic types
skip the reflected slot, while rich comparisons can try both receivers.
`__ne__` without its own method delegates to `__eq__` and negates its truth value.
Comparison expressions preserve nonboolean results and short-circuit chains.
Implicit source callbacks invalidate field caches across loops. Captured
`operator` binary callables and default `itertools.accumulate` addition use the
same direct dispatch plan.

Numeric special methods implemented by descriptors, subclass-priority rules,
custom three-argument `pow`, and container comparisons that invoke user rich
comparisons remain separate capabilities with positioned diagnostics. These
boundaries do not substitute pointer equality or a generic execution engine for
Python callbacks. The unchanged ACL lazy-segment-tree practice K example is
covered by standalone generated Rust in every integer mode.

Builtin `str.join` and `bytes.join` accept the registered typed sequence and
iterator families, including stored map/filter cursors, linked dictionary
views, and immediate generator expressions. Receiver and arguments are
captured before iteration. Generic sources collect concrete typed items before
validating their element types, preserving later iterator/callback errors and
shared cursor positions. The existing ordinary string collectors and the
class-frame string-list fast path remain available. Positional/keyword binding
errors, noniterable inputs and the first invalid element's index/type produce
Python errors at the original call.

Saved `str` bound `join` methods and the canonical `str.join` descriptor use the
same text join kernel. A saved method retains its original separator. The
descriptor validates its receiver and arguments before pulling the iterable.
Observing the identity or representation of a retained text method remains
a positioned diagnostic.

Generator body `StopIteration` becomes `RuntimeError` with its complete
original direct-cause traceback. Canonical builtin exception classes and
stored exception instances use the shared typed exception protocol. No type
error or unsupported operation is hidden by a runtime interpreter fallback.

Caught exception bindings support `args` and `__suppress_context__` reads
inside the handler. Explicitly constructed exceptions retain their typed
argument tuple and references to mutable arguments. Ordinary message-only
native errors expose their message argument. Specialized synthesized errors
that need unavailable typed inputs report the missing metadata at the read.
An explicit `raise ... from ...` sets the suppression flag, including
`from None`; an implicit context leaves the flag clear.


Captured source class references can be used by typed eager/lazy consumers,
including map callbacks. Their real __init__ signatures bind the already
captured positional, keyword and default values. Allocation retains the
captured class object and defining module; aliases and finite class/function
alternatives dispatch to the appropriate concrete constructor. Zero-length
sources never call the initializer. Invalid bindings raise Python TypeError
when the callable is actually invoked. Nominal NamedTuple factories and
non-None initializer returns require separate constructor protocols and receive
positioned diagnostics on this captured-callback path.


Typed C-iterator pulls preserve exception kind, payload and traceback until
the actual consumer decides whether `StopIteration` means exhaustion. A
`next` without a default forwards the original exception; a supplied default,
`for` and eager collectors clear it. Map/filter callbacks can resume on later
pulls. Strict map/zip clear source stops before validating lengths and retain
the callback's own exception. Chain advances past a stopped source; islice and
pairwise release their exhausted/error state; accumulate preserves its old
total and source after callback failure. Deferred Python caller frames follow
the clearing boundary, including recursive callbacks, rather than being
identified by line/name equality. Builtin C callbacks do not invent Python
frames. General iterator-object and source-function-object display remain
separate positioned capability boundaries.


Lambdas defined in immediately consumed generator expressions retain their
official lexical scope, target cells and fresh function identity. Escaping
lambdas share the generator's late-bound cells, while defaults are captured
at each original lambda evaluation. Nested generators and enclosing source
functions keep their own typed parent environments. Generator scopes are
selected from original AST/symbol identities, without synthesized callable
ASTs or an instruction stream. Runtime binding errors use the original
`<genexpr>` qualification. Stored generator suspension and unsupported function
object introspection remain separate capabilities.

Immediate canonical map/filter callbacks use captured original-node descriptors
when the shared solver proves their scalar/immutable item, default and result
representations and existing effect/ownership rules admit ordinary code. Lambda
defaults run once before iterable construction, including empty input; callback
bodies remain lazy. Source-function and canonical math callbacks use the same
captured-value invocation protocol. Unproved captures, mutable defaults, possible
StopIteration and float identity use typed callable storage selected before
emission. These ordinary callbacks emit Rust loops without function-object
allocation or fabricated Python Call/Name AST nodes. Float-valued map input to
sum remains a positioned unsupported consumer capability.

Live ordinary list loops retain source identity with per-pull borrows when
mutation or source binding changes require it. The allocation solver propagates
bounded source-owner sets through builtin lazy adapters and comprehensions;
it does not infer object identity from equal shapes or allocation sites.
Lexical value deletion drops the binding independently from references held by
iterators and aliases. Maybe-unbound cells retain positioned NameError and
UnboundLocalError behavior; the ordinary static callable/import identity ABI
does not yet expose generic deletion cells.

Closed scalar loops on typed function frames borrow stable local lists once for the loop. Reads, writes, augmented assignments and `len` share that borrow; mutable regions require a single list binding. The proof includes nested control flow and exhaustion clauses, preserves zero-trip and first-read name errors, and excludes callbacks, rebinding, escaping containers and accesses through other possible aliases. Other loops retain their native identity-preserving accesses.

Native integer bit queries accept saved bound methods and canonical descriptors
from `int` and `bool`. They share the fixed-width and BigInt arithmetic with
ordinary calls and validate the original receiver and arguments in Python order.

Proved builtin integer and boolean `bit_count()` and `bit_length()` calls inside
generator expressions do not require a StopIteration conversion boundary.
Their use alone therefore does not change the storage and loops of the enclosing
program. The proof uses resolved receiver types and callable identities;
source-defined methods with the same names and real `next()` effects retain
Python's PEP 479 exception chain. Unresolved callable effects remain conservative.

Ordinary loop transfers omit unused exit and feedback carriers when the original
binding cannot be read on those paths and its concrete storage has no Python
cleanup protocol. This preserves source assignments, mutations, exceptions,
zero-iteration behavior and live post-loop targets. Generator and comprehension
targets use their own official scopes. Captured cells, namespace observers and
unresolved calls retain conservative storage, including effects of reached
source callees and captured callbacks. An annotation without a value leaves the
existing binding intact.

Fixed builtin tuple projections from stable function-local bindings copy only
the selected field. A short immutable reference replaces cloning the whole
tuple, including chained fixed projections; the selected result is owned before
evaluating later arguments or callbacks. Original unbound-local errors remain.
Captured, module-owned, comprehension and generator bindings, widened local
storage and named tuple receivers keep their existing storage paths.

Canonical classmethods used directly as a call's attribute callee retain their
receiver and actual function in a stack payload, after attribute lookup and
before evaluating explicit arguments. This avoids allocating a temporary method
object for an identity that cannot escape that immediate call. Stored methods,
finite mixed targets, instance attribute overrides and expanded calls retain
their ordinary native method-object representation. Argument errors, captured
defaults, class namespace changes and source traceback frames keep their normal
evaluation rules.

Typed instances whose solved data fields are all fixed-width integers, booleans,
floats or None use independent `Cell<Option<T>>` slots inside the same stable Rc
object identity. Field access avoids a whole-object runtime borrow check.
Uninitialized and deleted fields remain distinct from Python None, and class
namespace fallback retains its original class-definition handle. BigInt integer
fields, reference payloads and cycle-collected objects keep their native shared
borrowed layout. This representation choice does not restrict accepted programs.


Plain classes with only proved fixed Copy scalar fields can use native value
storage when every reached write occurs in an implicit, nonescaping constructor
or a unique fresh local before publication. Constructor receivers borrow the
actual new value; factories update their real local slot. Aliases, captures,
postpublication mutations, explicit initializer calls, reflective namespaces,
identity/representation observations, custom attribute protocols, inheritance,
and unproved callable identities retain the normal native reference layout.
Definition-time positional and keyword-only defaults count as publication.
Indirect builtin observers in callback values and expanded arguments retain
reference storage as well.
Integer fields in BigInt mode retain reference storage. This optimization does
not specialize a class, module, library, or source name and does not remove
constructor, callback, namespace, or error effects.

An independent identity-demand certificate can omit private per-instance ID
storage and its TLS allocator for those value classes. It uses the original
reached source, solved contained types and canonical callable identities, with
a closed finite source/import/callback graph and no collector or finalizer.
Identity, display, hashing, container comparison and retained instance-method
consumers keep ordinary identity storage. Any retained canonical `id` capability,
or any unproved value owner, preserves every allocation in the shared logical
ID sequence, including allocations belonging to other owners. Unrecorded calls
are never assumed dead: their enclosing original statement must independently
be excluded by the same reached-statement filter used by native emission.
Unused default display implementations are omitted with the IDs; no fabricated
identity or representation is substituted. Actual class-definition metadata,
classmethod receiver identities, constructor/argument effects, missing-field
errors and exception frames remain unchanged. Unproved programs keep their
existing native representation. BigInt integer fields remain reference-backed;
other Copy fields can use the same identity-demand proof in every integer mode.

Compiled frames can also use scalar value facts that are separate from type
constraints. Original bindings, call parameters/results, instance fields and
registered list allocation origins contribute to one finite compile-time graph.
Every official producer and heap mutation must be modeled or widen the affected
fact to unknown, including imports, assignment expressions, with/loop targets,
deletion, comprehensions and in-place list extension. Missing inputs and unseeded
cycles are unknown; only an explicitly empty allocation can certify no elements.
Different constructor/context values and alias writes keep generic native code.
Integer literals and each supported operation normalize at the selected width;
expensive folds are bounded and remain native operations when unproved.

The initial consumer exposes a proved integer/boolean field value after the
original getter succeeds. It retains receiver evaluation, field-presence errors,
constructors, context operations, callbacks and source exception frames. A list
whose every possible inserted element agrees can supply a successful-read value
fact without assuming a nonempty stack or suppressing its runtime lookup.
Without a separate storage proof, class metadata and physical field slots remain
unchanged. Ordinary-path value
fact integration and proofs eliminating redundant lookups/calls remain unfinished;
this foundation does not claim their removal or a performance target.

A constant scalar field can omit its physical Copy slot only when independent
immutable-value, definite-initialization and observer certificates also hold.
Logical field names/indices and actual class metadata remain intact. Original
receiver/RHS expressions, constructor/default calls, callbacks and exceptions
still execute; the erased getter returns a normalized typed constant after its
actual receiver is captured. Missing or conditionally initialized fields,
class-member fallbacks, publication-time mutation, deletion, reflection,
unproved defaults/contexts and reference-backed integers keep their storage.
Canonical source/builtin identities come from solved callable payloads and
official bindings, including finite mixed callees; spelling alone never proves
an observation-safe builtin. This storage change does not establish removal of
the retained source/runtime calls or a performance target.

Ordinary scalar fields of a proved concrete local instance are read through its
existing local slot without cloning the receiver. This applies to fixed-width
integers, booleans, floats and None, while the existing getter retains missing
attribute errors and the existing lazy loop cache retains first-read timing.
Captured, module, comprehension and generator bindings, mixed receiver storage,
class namespace lookup and custom attribute protocols keep ordinary lowering.
Mutable and BigInt fields also retain their existing owned access paths.

Selected value classes declared directly in a source module can share their
class metadata after successful module initialization. Copies of those values
copy the shared metadata reference. Initializing or failed imports and distinct
runtime class generations retain owned metadata; reuse checks actual class
identity. At most one metadata record per eligible source definition is pinned
for the generated program's lifetime. Normal class lookup, classmethod binding
and explicit requests for an owned class reference retain the actual class and
module globals. Source classes with unproved value semantics keep their native
reference representation.


Synchronous source parameters of a proved value class can borrow their captured
actual value when every use of the official parameter binding is a plain Copy
scalar field load. Rebinding, captures, forwarding, identity observations and
escaping uses keep the owned native ABI. The physical call adaptation runs after
normal argument capture, so later arguments, exceptions and callback evaluation
retain their original order. Address-taken Rust functions, async/unsafe/const/extern headers, physical class
layouts with a custom destructor (including aliases), futures and unknown
physical call shapes keep their original ABI.


Native recursion-depth counters can be omitted for an entirely synchronous,
closed, acyclic source graph with a certified depth below 256 and a sealed
default limit of 1000. Import initializer edges are verified explicitly. A
physical graph bounds synthetic call spans between source activations; positive
counter cycles and opaque trait callbacks prevent this optimization. Recursion
limit setters (including captured adapters), runtime compilation/reflection,
generators, finalizers, unproved calls and changing control state retain the
ordinary native guard. Actual calls and exception-frame propagation remain.

Already-proved immutable value classes can use scalar field slots without an
additional missing-value tag. A canonical initializer must assign every field
on every normal exit, and every initializer read must follow its assignment.
The proof follows official parameter bindings and structured branches. Field
deletion, class member sharing, raw or reflective allocation, unproved receiver
escape, loops and structured cleanup retain the previous optional field layout.
Fresh factory updates preserve the same initialized slots. Missing fields and
first-read errors keep their existing behavior; this optimization adds no new
language capability and does not change integer normalization.


Exact synchronous class-reference parameters can borrow their captured class
when every use of the official parameter is an ordinary class data attribute
load and its owner has the closed value-class capability. Rebinding, aliases,
closures, forwarding, returns and method/descriptor attribute uses retain the
owned parameter ABI. Attribute values, including mutable list contents, are
still looked up and captured in their original order. Class identity and stored
bound methods remain the actual runtime objects. Unknown Rust ABI shapes,
address-taken functions, futures and observable destructors prevent borrowing.


Eligible value classes can retain a plain process-lifetime reference to their
class metadata when module execution is proved unique. This requires the full
closed finite-depth certificate and every reached fixed-name import to be an
original direct module-body statement. Runtime importer/reload/loader APIs and
import-hook/cache namespaces prevent this specialization. Failed-import retry,
callback imports, conditional/loop imports and unproved programs retain the
owned-capable metadata carrier. Constructors still evaluate their actual class
reference and arguments in the original order. Class aliases and pending module
initialization keep their nominal identity.


The synchronous context-borrow ABI also covers generated constructors. It uses
the same shared-field, nonescaping-use, synchronous-header and function-address
guards as ordinary source calls. Retained or returned contexts remain explicit
owned clones; futures, qualified/escaping functions and custom context drops
retain their original ABI. Constructor arguments and module context captures
keep their original evaluation order.

Immutable class callable lookup: for a proved Copy-field value class defined directly in its module, an unchanged direct method binding can use its compiled function identity and the captured class module without loading the namespace slot. Class-body rebinding, function metadata observations, lexical captures and unproved value layouts retain ordinary native namespace lookup. Definition-time defaults and descriptor binding keep their original order.

Ordinary native unpacking supports mixed name and builtin list-index targets, including character swaps, fixed nested tuple/list targets, dynamic tuple sources and generator consumers. Each unpack level captures its values before storing targets from left to right; a later index observes earlier assignments and an error preserves earlier stores. Shared list elements retain their handles. Unproved slice, mapping or attribute places report the missing ordered store adapter at the original target. Class-field and descriptor targets retain their existing class-emitter path.


Module context switches can borrow the existing execution context when the
actual globals Rc is identical. A different globals object retains the ordinary
owned context, including failed-import generations with the same module number.
This optimization requires the finite synchronous runtime certificate and a
shared context layout without custom destruction. Only compiler-private module
bindings in synchronous functions with borrow-only context uses qualify.
References must call an unqualified direct function with a concrete
`&ClassScope` parameter; unknown, generic, qualified or retained references keep
the original context. Module expressions keep their normal evaluation order,
and retained or returned context clones remain owned.

Builtin list reads with an exact integer literal `0` or `-1` use the first or last element directly, retaining the original positioned IndexError and mutable element identity. Other literals, computed indices, booleans, custom index protocols and other sequence types keep their existing native paths. This applies to ordinary, shared nested and typed class list storage without a runtime fallback.


A certified finite synchronous program can share the execution-context control,
input/output and module-cache roots as one common owned allocation. Each actual
root constructor creates its own common state. Module switches and retained
context clones share that state, while globals keep their original distinct Rc
identity. Existing inner root Rc types and explicit retained clones are
preserved. Exact private constructors/layouts and a global field-use seal are
required; aliases, custom destruction, alternate construction/destructuring,
root moves/replacement, layout/count/address observers and unproved runtime
forms retain the original native context. Source calls, stream cursors, module
initialization/failure, exceptions and frame propagation remain unchanged.

Function-local list bindings with fresh allocations and no escaping aliases can
use owned `Vec<T>` storage even on the class/frame path. Physical layout follows
the official binding separately from the Python element type: homogeneous lists
use their concrete element type, while heterogeneous lists use a finite enum of
the inferred alternatives. Repetition preserves shared child-object identities.
Direct indexing, indexed stores, `len`, `append` and `pop` access the vector
without cloning the outer list handle or taking a RefCell loan for each access.
Canonical list construction,
list literals, comprehensions and literal repetition construct vectors directly.
Direct `for` loops and immediate builtin `enumerate` loops also keep an owned
vector when the official binding has a single fresh definition and no escaping
uses. Each pull clones only the current element and releases its Rust reference
before executing the body, so element writes, `append` and `pop` affect later
pulls just as in Python. Nested loops retain independent cursors. Rebinding,
retained iterators and unproved enumeration arguments keep shared storage.
Captured, returned, aliased, reflectively observed or otherwise unproved list
bindings retain identity-preserving shared storage. Fixed heterogeneous records
use the separate positional and physical-tuple proofs described below.

Direct builtin `str.upper()` and `str.lower()` calls are supported in ASCII
mode. `bytes.upper()` and `bytes.lower()` preserve non-ASCII bytes in either
string mode. Receivers and explicit arguments retain their evaluation order,
including calls that raise a signature error. Classes with methods of the same
name retain ordinary method dispatch. Unicode string casing still reports the
missing Python-compatible case-mapping and conditional-casing implementation.
Zero-argument immediate calls can also project a finite builtin receiver domain
containing strings or bytes plus integers, booleans, floats or None. Only text
alternatives contribute a returned value; other alternatives raise AttributeError
with their actual builtin type name. The receiver is evaluated once. Mixed
receiver calls with explicit, keyword or expanded arguments, stored bound methods,
and user-class alternatives still need a pre-argument attribute lookup adapter.


A nonescaping builtin list field of a plain native class can reside directly as
an `Option<Vec<Element>>` in its existing identity-preserving object. Fresh
at-most-once constructor assignment, official self bindings, canonical implicit
initialization and every reached field use must be proved. Object aliases share
the same vector; escaping/replaced/shared-argument lists keep their ordinary
shared storage. Scalar, finite-union, heterogeneous tuple and shared-reference
elements retain their existing ABI and child identities.

Selected indexed places capture the owner and check field presence before index
effects. Element snapshots and stores use short owner borrows that end before
source callbacks. Assignment/AugAssign keep Python evaluation and error order;
old element destruction happens after releasing the owner borrow. Reflection,
custom allocation/attribute protocols, initializer reset, GC/finalizers and
owner address/representation observations prevent this initial optimization.
The generic list type is unchanged and no whole-vector cloning getter is emitted.


Ordinary modules and function wrappers can select fixed-list positional
constraints without declaring a class. The choice runs before either emitter
and uses reached shared AST/type facts plus solved allocation provenance for
unpack, constant slot, record iteration and keyed sort consumers. Merely
printing, measuring or leaving a heterogeneous literal unused does not force
that route; uniform ordinary scalar paths remain available. The immutable
analysis heap stores symbolic type/allocation constraints, never source values
or runtime object uniqueness. The positional emitter still validates slot
mutation and escape independently. Failed lowering never selects another
emitter, and no marker class or input-source rewrite is performed.

Reached heterogeneous list literals with closed per-element facts can select
positional analysis even when coarse aggregate mutation constraints are unresolved.
This is an upfront capability choice, not a type or ownership proof: the selected
model still validates indexed updates, aliases and every operation. Compatible
constant-slot stores and alias-preserving augmented updates use the existing
finite typed list storage. Ordinary print/length-only and homogeneous list code
keeps its existing selection. Correlated writes through a union of list and
non-list receiver kinds use the finite builtin indexed-store adapter where its
receiver and index protocols are proved.

Indexed assignment through finite builtin receiver alternatives supports actual
list, deque and array storage and Python errors for immutable builtin arms. The receiver and
index are captured once after the assignment RHS; augmented assignment captures
the old element before its RHS. Each mutable arm uses its own element
representation, retaining shallow aliases and child identity. Custom item/index
protocols remain separate capabilities. This adapter does not introduce a VM or
change list storage globally; ordinary homogeneous arrays keep their selection.

Immediate calls to a proved immutable, monomorphic synchronous classmethod can pass the captured class reference and its actual defining module directly to the original compiled body. Callee evaluation precedes explicit arguments; the existing argument binder, defaults, exception frames and recursion rules remain in effect. Retained methods and unproved mutable class/function layouts keep their ordinary native callable representation.

A private fixed-schema heterogeneous function-local list can use a separate
physical tuple place such as `Option<(NativeInt, NativeText)>`. The semantic
value remains a Python list. Selection requires original lexical bindings, one
fresh literal definition, converged position types equal to the literal fields,
and no whole-list alias, capture, return, identity observation, resize or slot
type change. Constant indices, builtin `len`, compatible stores and explicit
unpack access the physical fields directly. Unpack snapshots all source values
before target effects; binding and bounds failures retain their source positions.
Child values keep their existing shallow value/reference ABI. Unproved records,
dynamic indices and interprocedural list values retain the existing vector or
shared-handle storage.

A fixed-schema heterogeneous class list field can also use a physical tuple in
its existing object. It first satisfies the nonescaping owned-field proof, then
requires one original literal, stable concrete slot types and only constant
integer indices or builtin `len`. Each selected slot has its own typed getter
and setter, without a vector allocation or a uniform tagged-element accessor.
Literal elements are evaluated before the target owner, and short owner borrows
end before callbacks or old-value destruction. Missing fields and bounds errors
retain their original order. Owner aliases and shared child values preserve
identity. Whole-list aliases/unpack, runtime indices, field replacement, resize
or changing slot types retain the existing vector/shared-list representation.

An exact synchronous constructor call returned with the same nominal instance type can forward its compiled Result directly. Argument/callee captures, defaults, actual module context, source call guards and error frames remain in their original order. Non-tail expressions, result type conversions, recursive callers, context-manager control returns and unproved call forms retain their existing native return path.

Immediate global calls with one proved source-function definition capture the actual stored module and closure/function-instance payload before explicit arguments. Global initialization errors, shared defaults, captured cells and failed-import module generations retain their existing behavior. Callable storage in every scope uses the exact target-family representation described below.

Private list length shortcuts require the original callee to be an unshadowed official module lookup of builtin `len`. Inline-comprehension targets with that spelling retain their actual captured callable, argument evaluation, mutation and error behavior. The positional effect analysis separately recognizes an exact captured builtin `len` payload as read-only while retaining all lookup and argument code, so safe builtin aliases keep their existing slot precision. These rules apply to local vectors, fixed local records and private class list/record fields.

Private function-local matrices with structurally fresh rows use recursive `Vec<Vec<T>>` (and deeper vectors) when every use is a scalar index path or a length query. Scalar rows can be fresh literals, comprehensions, or literal repetitions; outer repetition, row aliases, row replacement/resizing, captures and whole-row escapes keep shared list storage. Intermediate indices are checked before later index expressions, and assignment/augmented-assignment retain Python evaluation order. The same pre-emission certificate enables eligible classless programs only when all reached argument contexts agree on the nested scalar kind; flat arrays and polymorphic matrix functions keep their existing selection. Global semantic list types and other function/field/parameter ABIs are unchanged.

Reached native class/frame functions can instantiate independent original-AST bodies for closed argument-type contexts instead of carrying a joined numeric or object union through every call. The original definition still owns callable identity, signature, defaults, module and capture state; instances share semantic object/container effects while keeping separate local/argument/result cells. The initial certificate excludes constructors, decorated/generic functions, variadics, lexical capture environments, nested callable/generator state and mutable container result carriers. Exact scalar, instance and tuple arguments are instantiated with a finite context budget; unproved or widened contexts use their already analyzed ordinary native body. This changes neither backend selection nor source binding/evaluation order and introduces no runtime interpreter.

Parameter-only synchronous frame calls can omit an unused invocation module view and lexical-parent argument after original-source effect analysis. Defaults, observed function identity, source operator calls and error frames retain their semantics; required module and environment captures use their actual source payloads. Bodies with captured/global names, nonliteral defaults, nested environments, explicit calls, augmented assignments, or unproved implicit truth/iteration/index protocols keep their ordinary native context.

Native callable storage uses the exact proved target family in globals, locals, arguments, fields, defaults and captured cells. A singleton source function, builtin or bound method has its own payload struct; a real finite join has an enum containing only its possible targets. Required source captures use the actual defining module, lexical/lambda environment and repeated-definition instance data. Bound method payloads retain their actual receiver and function. Capturing these values still precedes explicit arguments, so later binding replacement, shared defaults, errors and identity behave as before. Singleton calls unpack their payload and invoke the compiled target directly; static ordinary function aliases retain their existing direct native specializations.

A proved private non-Copy class instance can use an owned Rust struct with
borrowed method receivers instead of an `Rc<RefCell<...>>` object. Selection
requires every instance to originate in one fresh official function-local
constructor binding, with no whole-object alias, capture, return, parameter
escape, identity/representation observation or custom lifetime protocol.
Existing field proofs independently choose embedded vectors or shared child
handles; vectors are never cloned to simulate object sharing. Method lookup
and actual defining-module capture precede arguments, while mutable receiver
loans begin only after arguments have been evaluated. Reentrant method/index
calls, conditional field initialization, zero-trip unbound locals and source
errors retain their order. Shared, escaping and unproved objects keep their
existing native storage. This first placement certificate excludes class
record fields and explicit initializer reentry.

Private callable module and lexical-environment captures are omitted when the
original invocation/default summary proves them unused and every reached value
consumer has a closed transport/callback or nonobserving role. The certificate
covers exact native payloads in locals, formals, fields, globals and containers;
it does not replace source functions with reconstructed current-module values.
Original definition/default evaluation, binding-existence checks and receiver
lookup still occur in Python order. Same-target identity/equality, implicit
container comparisons, hashed keys, metadata, unproved native roles and heap or
address/lifetime observers retain the required original captures. A saved bound
method always retains its actual receiver and method-object identity. Recursive,
suspended or unclosed graphs retain the existing complete native payload.

A proved readonly primitive function or method parameter uses its existing
native argument directly, without a second `Option` local or repeated unbound
checks. The signature and Python argument/default evaluation remain unchanged.
This requires both the official symbol table and every original binding
producer to exclude rebinding, deletion, capture and namespace observation.
Inline comprehension targets retain their separate official ownership. The
initial certificate covers exact fixed-width integers, bool, float and None;
BigInt integers, unions, non-Copy values, captured or mutable parameters,
suspended/recursive functions and generator-expression bodies retain their
existing storage.

Immutable plain class bindings can supply an explicit borrowed defining-class
context to certified synchronous instance methods and their closed same-module
factories. The certificate uses original binding producers and every reached
entry, rather than a lexical class number: failed imports can execute the same
definition with different module globals. Eligible own-class construction and
immediate builtin type tests use that actual context without another module
global lookup. Callee lookup, arguments, defaults, constructor bodies and source
errors retain their original order. A by-value receiver gets an independent
metadata snapshot before its value is moved into the call. Mutable builtins or
class bindings, unbound or retained method entries, externally called factories
and unproved publication paths keep their existing native binding/context code.
This proof changes neither semantic class identity nor backend selection.

Closed ordinary recursive source functions and long acyclic source call chains
can use source-specific typed heap continuation frames. Each frame contains the
original function's concrete Rust locals and captured intermediate values; a
compiled control-flow match resumes the original source blocks. This path emits
no boxed futures, polling scheduler, universal value carrier, or instruction
interpreter. Python's current recursion limit and source exception frames remain
part of every logical call, including tail calls. A Result-returning entry point
does not imply that its source body is eligible for no-suspension borrowing.

The initial continuation certificate covers closed top-level functions with
owned scalar arguments, locals, and results; ordinary conditionals, builtin
list/tuple/range iteration, and proved direct source calls are supported.
Existing atomic statements retain their established lowering, including shared
list inplace operations, fused input unpacking, annotations, and sorting.
Uncertified class protocols, closures, escaped source callbacks, defaults,
generators, cleanup protocols, and suspension inside assignment/loop targets
retain their existing native calling convention. This is an upfront capability choice, not a retry
after failed conversion. The separate native type inference limit can still
reject sufficiently long dependency chains before this calling convention is
chosen. Try/exception-state and suspended-place normalization remain separate
prerequisites for extending this path.

An exact class parameter can also provide the namespace for plain builtin data
attributes in a synchronous function or a proved canonical classmethod. Such a
body can omit its unused incoming module view; an immediate private classmethod
payload then retains the actual captured class without an extra module clone.
Current class-attribute values, deletion and missing-attribute checks, shared
lists, indices, defaults and source error frames keep their existing code.
Actual saved classes therefore retain the namespace of their own import
generation. Inherited or custom descriptor members, nonliteral defaults,
observed callable metadata and bodies that read global names keep their existing
native context.

Native class/frame type inference schedules dependent function bodies when their
argument, result, reachability or scope facts change. Every scheduling wave also
runs the original full source-order analysis and publishes shared heap facts;
there is no fixed 96-pass cutoff. Empty-storage defaults still trigger a new
analysis phase, and recursive structural layouts retain positioned diagnostics.
The shared constraint analyzer and Python frontend retain separate recursion
limits; this change does not claim support for every arbitrarily deep source
or call dependency. Typed continuation exception unwinding is emitted once,
so its source size grows with the reached call sites rather than duplicating
the complete unwind table in every call/error branch.
Context-manager analysis defers unresolved manager and `__exit__` result kinds
until their source producers have supplied type facts. An unknown exit result
does not imply an exception-suppressing path or invent an implicit None return.
Resolved suppressors retain the existing Python cleanup/control behavior.

Shared source-call constraint analysis uses an explicit compiler transfer stack
instead of one host-language call frame for each acyclic source dependency.
Arguments, defaults, callbacks, caller allocation references and effect scopes
retain their original depth-first analysis order. An analysis abort closes every
suspended effect and iteration scope. This is compiler bookkeeping; generated
programs receive no instruction interpreter or general value execution loop.
Actual recursive source edges retain their conservative abstract summary, and
the separate fixed-point convergence and loop-analysis policies are unchanged.
This change does not alter the host recursion limit or Python's runtime logical
recursion behavior.


Plain source instance methods can also use typed continuation frames for self
and mutual recursion, including exact instance parameters and results. The
compiler's invocation producer ledger retains the original receiver before
explicit argument evaluation. Existing shared instance handles preserve aliases;
certified immutable value layouts keep their original identity and metadata.
No borrowed receiver, owned-vector loan, or emitter-local reference crosses a
frame transition. Atomic scalar/list field operations keep their established
lookup, error, and mutation behavior.

This initial class path requires flat builtin instance fields and canonical
plain class/method bindings. Captured bound/class methods, linked class/function
generations, source operator callbacks, suspension inside construction, source
cleanup, and unproved object-representation/lifetime observers retain their
existing native convention. Bounded constructors remain direct: their physical
object result is distinct from the initializer's None result, and the internal
initializer shares the constructor's logical call-depth entry. A Result entry
still grants no additional no-suspension borrowing eligibility.

Canonical builtin function values have typed identity carriers independently of
whether their operation has an adapter. Linked builtin namespace reads preserve
the actual current payload and defining module generation, including failed
imports, retries, aliases and global-name fallback. A proved same-block store
can narrow a subsequent builtin payload read; the physical namespace still
retains every reaching alternative. Observing an unsupported original builtin
operation produces a positioned capability diagnostic. Sealed one-argument
builtin signatures can still raise their real binding errors.

`round()` supports builtin integers and booleans with an integral or `None`
`ndigits`, captured aliases, keywords, decimal ties-to-even, and the selected
integer policy. Fixed-width results wrap and BigInt results are exact. Binary64
rounding and user-defined `__round__`/`__index__` dispatch remain unsupported.
Finite absent attributes of sealed builtin values raise `AttributeError`; such
an error arm does not prevent a later inference pass from adding a source
instance alternative.


Ordinary native helpers receive only the input/output services required by their
original-source body and conservative transitive call facts. Pure helpers can
have only their Python arguments; output-only helpers keep the output buffer.
The canonical `input()` operation also retains output because it flushes pending
output before reading. Captured aliases and every solved callable alternative
contribute their actual service demand. Unknown identities, incomplete data or
callback protocols, and unregistered source operations retain the previous
service ABI.

This changes trailing compiler service arguments, not Python argument capture,
default binding, global callable generations, source call execution or exception
frames. A service-demand fact grants no additional no-suspension or ownership
eligibility. Frame-based helpers retain their separate calling convention.

Checked source-binding access plans separate immediate-call presence from stored
callable payloads. A closed same-generation class context can check an immutable
module function binding before explicit arguments without cloning an unused
module capture. The original slot and first-class callable representation remain
unchanged; saved aliases, defaults, actual import generations, missing-name
errors and argument effects keep their order. Unproved entries, externally
called factories, builtin fallback, captured environments and namespace/lifetime
observers retain their existing typed payload capture. Presence and owned reads
use distinct accessors even for the same binding. This does not prove early
publication or replace mutable namespace storage with readonly cells.

Named keyword labels in ordinary source calls do not require IO services. Their values retain their original evaluation order and transitive service demands. Mapping argument expansion (`**mapping`) retains the conservative service ABI until its expansion protocol is certified.

`sum()` supports builtin integer and boolean elements in typed sets, dictionaries (keys), and live dictionary key/value views, including captured builtin calls and `start=`. Both arguments finish evaluation before iteration starts. Empty iterables preserve a boolean start; nonempty boolean/integer folds use integer addition with the selected wrapping or BigInt policy. Floating-point and user-defined addition protocols remain outside this adapter.

Closed singleton source-call regions can use owned typed continuation frames
even when another reached component needs the existing asynchronous adapter.
The compiler checks the complete explicit and implicit producer graph, source
control and target evaluation rules, and every physical frame argument before
selecting a region. Transfers capture the actual callable before arguments and
use its original signature/default binder and actual defining module; they do
not reconstruct a current module from a cache. A selected recursive component
uses one native driver, with the existing logical recursion depth and traceback
frames. Physical `Result` entry points do not grant `NoSuspend` or borrowing
certificates. Lexical environments, finite alternatives, implicit callbacks and
suspending assignment places without an owned transfer rule retain their
existing conventions. Cleanup and exception payload layouts can coexist with
independent selected regions.

Readonly source parameter bindings can load from their initialized native Rust
arguments without optional local storage. The same proof covers closed tuples,
mutable builtin lists and immutable value carriers, while preserving the normal
value-cloning rules. Rebinding, deletion, captured environments, namespace or
lifetime observers, and borrowed physical receivers retain their existing
storage. List content mutation alone does not rebind its parameter.

Native list element places normalize signed indices and use safe Rust slice
access for the bounds check, avoiding a second indexing check after validation.
Negative indices, minimum signed integers, oversized BigInt indices and original
read/assignment errors retain their Python behavior under the selected integer
policy. Element reads and writes preserve source evaluation and destruction
order; no unchecked memory access is introduced.

Typed namespace list reads may borrow a current class or source-module slot
instead of cloning its list handle when the element and index have closed
builtin scalar kinds. Member-presence and bounds checks remain at their
original source positions. Effectful indices and source graphs with collection,
finalizers, suspension, reflection or reference observers retain the ordinary
native path; loans end before source exception handling or cleanup.

Distinct direct module-body function definitions may publish to the same
Python name. Each original definition keeps its own native plan and default
storage; saved aliases retain that definition and its actual defining module
generation. Calls through a redefined name capture the current typed namespace
payload before arguments. Defaults finish before the new binding is published.
If any solved possible target of a redefined name has an invalid argument
binding, the existing captured-call binder is selected before emission to
produce the real call error after argument effects. This binding-error check
does not change the existing route when every solved target binds.
Distinct nested definitions of one lexical name retain their original default
storage and saved aliases. The live binding changes only after successful
default evaluation. Module declarations in repeating control flow still need
a separate per-execution binding path.

Private owned objects can store proved initialized scalar and vector fields as
their concrete Rust types. Ordered constructor and method summaries check every
read before initialization and every normal constructor exit, including branch,
loop and argument evaluation order. Partial reads, missing conditional fields,
unknown cleanup, escaping receivers and lifetime observers retain their original
presence checks. Internal allocation-free placeholders are never source values.

When the existing certificate proves one actual class generation, immutable
value objects need no per-element metadata reference. A zero-sized carrier uses
the same pinned actual class reference; class namespace changes and both clone
protocols retain their behavior. Unproved generations keep the existing retained
metadata representation.

Immediate binary, unary and rich-comparison calls may reuse the actual class
reference already captured for that exact source method lookup. The original
signature and defaults are bound before matching the source definition and its
class owner; native specialization keeps that source identity. This removes a
duplicate metadata projection without changing the captured callable, module
generation, argument order, reflected phases, source body or error propagation.
Unmatched targets and descriptor roles retain their existing context transport.

Direct linked-constructor choices are recomputed as binding analysis converges.
A class alias whose stored kind gains other alternatives uses the existing
finite captured-call plan, preserving the saved actual class reference and
non-callable errors after argument evaluation.


Native source-state witnesses can carry an actual successful source append's
Copy scalar through a closed `with` body into private helper and constructor
entries. The initial certificate requires a closed synchronous graph, unique
module generations, plain namespace list slots, complete alias and callable
role effects, and no observable capture/drop changes. Mutations and unproved
alias, callback, iterator or producer effects invalidate the affected witnesses.
The checked append,
pop, binding/default logic, error frames and cleanup still execute normally.
The original list receiver and lookup remain checked unless an official readonly
class-reference formal and the same live witness prove that the binding and
namespace slot are still present on the same actual class generation. Other
receivers retain their complete evaluation and errors. Private entries use the same physical
execution-context borrow proof as ordinary native entries, retaining ownership
for escaping, suspended or otherwise unproved uses. BigInt integer payloads
and other non-Copy witnesses retain the existing checked path. This is an
optional optimization certificate and does not select a different backend or
reject an existing source when unproved.

Completed scalar list reads can be carried through registered native input,
text, type-test, unpacking and immediate comprehension phases when their full
native and source effects preserve the tracked list. Callback transport checks
every phase against all transported facts; temporary receiver changes during
sorting cannot reuse an earlier value. Ordered definition/default and assertion
transfers preserve the successful source edge without evaluating lazy annotations
or failure-only messages. Nested ordinary functions use the existing unused-parent
certificate and retain their original callable payload, binder and defaults.
Unknown protocols and lazy cursors retain checked native operations.

Saved standard-input reader aliases participate in the same closed native-call
proof as their direct forms. Only the exact registered reader carrier, zero-argument
call and matching result representation qualify; source methods and mixed callable
alternatives retain their existing source-call graph and observer checks.

Ordinary `for` loops use their registered iterator creation and pull effects;
they do not truth-test the iterable. Complete pull, target and body effects
are checked before carrying facts over a backedge. Identity tests retain operand
effects without inventing an equality callback. Normal successors are distinct
from terminating `return` and `raise` edges. Augmented assignment includes the
target, right operand, in-place operation and final store effects.

Eligible private entries are all registered before their bodies are analyzed,
so source definition order does not decide whether a call can carry a witness.
Declared entry variants share the original source plan's binding, call-height
and parameter-borrow certificates. The existing physical Rust shape, escape,
destructor and bounded-call checks still apply; unknown entry shapes retain
their checked native representation.

Typed-vector element updates (`+=`, `*=`, `/=`, `//=`, `%=`, `**=`, and other
operators with an implemented native value operation) preserve Python's
receiver/index/read/right-hand-side/store order. Every source index runs once.
The read and write use their respective bounds errors; a negative index is
checked against the length at each phase, retaining mutations between them.
Unique homogeneous containers keep `Vec<T>`; shared float-list storage retains
container alias identity without treating copied float values as Python object
identities. Floating tuple values can be constructed, indexed, unpacked and
printed using Python float formatting. Operations requiring identity-aware
floating element comparisons still report their positioned protocol diagnostic.

Numeric matrix storage follows allocation and escape proofs across the entire
source scope. Independently allocated rows can remain `Vec<Vec<T>>` when only
closed numeric cell operations observe them. A row projection captures its
owner and normalized index; reads and writes access that original row instead
of cloning its contents. Observable aliases and live mutation during iteration
keep shared object identity.

Literal `str.format` templates lower through Python's official field parser to
direct typed Rust string construction. Positional, named and automatic root
fields, escaped braces, `!s`/`!r`/`!a`, and nested specifications preserve
argument and formatting-stage error order. Literal field paths can use fixed
tuple indexes, including nested fixed tuples. Runtime `str.format` templates
parse positional, automatic and named roots over closed builtin scalar types.
They use the existing typed formatting helpers, including nested specifications
and conversions. Attribute or subscript traversal reached in a runtime
template raises a positioned `NotImplementedError`. Expanded arguments,
nonliteral `str.format_map`, and literal field paths beyond fixed tuple
indexes retain conversion diagnostics.

Immediate canonical `map(int, input().split())` unpack/list consumers can borrow
the input reader's reused line buffer until integer collection finishes. Stored
maps, aliased input bindings, callbacks and later argument effects retain owned
snapshots. Prompts, implicit input flushing, explicit print flushing and
interactive pipe behavior are preserved. This removes per-line text allocation;
it does not remove Python input's per-read output-flush cost.

Concrete `None` conditions preserve evaluation of the original test while
omitting the unreachable branch from native type execution. Official local
bindings remain local: an unbound read still raises `UnboundLocalError` rather
than falling back to a global value. Unknown conditions never establish this
proof, and a later type widening invalidates an earlier branch mask.

Closed TypeVar construction also permits function/control-flow imports when
every resolved module prefix and imported child is a canonical native adapter
without a Python source initializer. Source-module retry boundaries remain
explicit diagnostics. Empty primitive `str.format` specifications retain only
the required string conversion helpers.
## CPython-compatible typed set tables

The typed frame backend stores admitted builtin sets in a concrete CPython
3.14.4-compatible table, retaining the first equal key and the original mutable
set identity. Supported keys remain integers/bools, None, bytes, representable
strings, and recursively supported immutable tuple layouts. Custom/floating
hash/equality protocols and heterogeneous key families without a proved ABI
remain positioned conversion errors.

The target hash layout is 64-bit little-endian CPython with SipHash13, using
the LP64 seed parser of the Linux reference target. Generated
code uses its own process secret and respects the existing `PYTHONHASHSEED`
variable when secret-dependent set hashes are retained. Equal explicit numeric
seeds give comparable CPython/Rust traversal; independently randomized processes
do not promise equal traversal. Unneeded text hashing, Unicode data and their
notices are omitted from numeric-only helper selection, including without the
final optimizer pass.

Native construction, add/remove/discard, zero-argument pop, copy, clear and update
preserve table history. Source iteration, stored cursors, list/tuple collection,
display and callback sorting use the actual table. Dictionary storage and the
ordinary NativeKeySet backend remain separate. Observer selection uses actual
shared set-allocation/type facts, so unchanged ordinary membership/total-sort
paths can keep their existing backend.

Canonical `list.extend` also consumes these set values and stored set cursors.
Cursor acquisition precedes the original iterable's length hint. Set cursor
hints use the actual shared cursor state: live size mismatches return zero and
the following pull raises the set mutation error, while an exhausted cursor
stays exhausted. Same-size replacements can leave unread keys after the
original budget reaches zero. A negative remaining hint raises `ValueError`
before any pull; it is never clamped to zero. These set capabilities do not
relax the separate dictionary cursor admission boundary.
Finite alternatives of set/list source values use their actual typed source
arms. A finite union of distinct already-created cursor families still needs
the separate iterator-value transport adapter and retains its positioned
provider diagnostic.

Canonical `list` and `sorted` materialization consult the original iterable's
length hint after iterator acquisition and before the first pull. Native
iterators use their provider's explicit absent-hint or checked-state capability,
including signed set cursor budgets and range overflow. Original source-object
length callbacks run once; a returned cursor's hint does not replace that owner
callback. An unregistered provider remains a positioned conversion error.
Python 3.14.4 tuple and bytearray constructors do not request this hint; reducers,
comprehensions and set updates also retain their own hint-free consumption.
Iterable `bytes` construction remains an explicit unsupported conversion
protocol, rather than silently skipping its required original-owner hint.
Direct range materialization retains the ordinary native Rust loop. It checks
the original captured bounds and reserves the resulting vector before pulling;
reversed ranges retain the same structural count. Source argument evaluation
and zero-step validation precede that hint. Stored or returned range values
which need the typed value transport select the corresponding native frame
adapter from canonical callable and actual range-producer facts.

Literal construction planning consults the official compiler with optimize=0
on a copy of the original enclosing expression and its actual consumption
context, including lazy wrappers, reused chained comparisons and linked source
units. Only construction instructions attributed to that original literal are
used. Fixed-width metadata constants follow the selected integer policy. Emission
continues to evaluate the original nodes with the selected integer policy;
compiler-host hashes, secrets and frozen-set slot order are never embedded.
Starred set literals and unproved enclosing compilation contexts retain precise
conversion diagnostics. Stored set-method values, additional set algebra and
unimplemented argument/error signatures remain separate compatibility gaps.

Exact builtin dictionary sources use CPython's dictionary bulk-resize path;
admitted defaultdict and Counter sources insert incrementally. Mutable-set
membership queries are supported when the stored builtin key family is proved
disjoint from frozenset equality, preserving both original operand evaluations.
Unproved frozen/custom equality families retain a positioned diagnostic.

Mixed-history frozen constants remain an explicit compatibility gap. CPython's
compile-unit constant cache can reuse an equal frozen set first constructed in
unused, nested or subsequently eliminated source. The current adapter inventories
possible original typed constant construction histories per SourceUnit, including
constant segments in unused starred literals, and admits a cached family only
when every possible history is identical or the existing closed effect/alias
certificate proves that only order-insensitive results escape. Other differing
possible histories produce
a positioned constant-pool-origin diagnostic; their original cache provenance
has not yet been reconstructed. No compiler-host frozen-set layout is embedded.
Failed isolated metadata probes are recorded as an incomplete inventory, rather
than as evidence that a contributor does not exist. An incomplete original
SourceUnit blocks observable frozen-constant families with the failing source
position and missing proof in the diagnostic. The existing closed effect/alias
certificate may still establish that the unknown history is irrelevant; the
target literal's own typed operand history must always be proved. A successfully
proved runtime operand excludes only its own constant run. Other SourceUnits
retain their separate inventories. This conservative boundary also covers
unused, dead, default-value and lazy-annotation contributors.
Module comparisons use fresh source compilation with bytecode-cache writes
disabled; external `.pyc` constant serialization/history is not bundled.

The set table/compiler-history target is CPython 3.14.4 with the default GIL.
A unique entry-module string-set literal can use metadata from a fresh
isolated compiler to establish whether CodeType interning replaces any of
its original string objects. The Rust output reconstructs the set in its
original table order when needed, using the executable's hash seed.
Compiler-host slot positions and hash values are never embedded.
Missing metadata, imported-module intern history, ambiguous literal origins
and custom interpreter startup state retain compatibility boundaries.
Unchanged strings and closed order-insensitive uses need no process probe.
Nested tuple strings keep their outer tuple identity, and dynamic set
construction continues to use the existing typed path.

Finite alternatives of existing registered native cursor handles can pass through
branches, source-function arguments and returns, and their typed consumers. The
ordinary Rust union enum carries the selected original handle; it neither creates
another Python iterator object nor resets a cursor. Each pull dispatches only to
the selected compiled provider, and yielded values use the ordinary finite type
join. Analysis joins the alternative callback environments without executing all
callbacks sequentially. Iterator ownership, captured source values and length
hints follow every actual provider alternative. Builtin consumers and admitted
source `__iter__` methods retain the same cursor identity and partial state.
Retained generator expressions also keep the selected outer cursor handle.
Source generators can retain existing core builtin cursor handles when their
actual raw ownership graph and complete owned payload facets prove that the
frame remains acyclic. Parameters/defaults capture the original handles once;
body execution stays deferred and shared cursors keep their live partial state.
The proof covers all finite alternatives, actual lexical cells and canonical
`__iter__` returned handles used by suspended loops. Unknown provider/callable
captures, collected-instance roots, borrowed receivers and unproved cycles
remain positioned ownership boundaries. This initial facet supports the core
builtin cursors and canonical integer-word snapshots; it does not claim complete
suspended callable/provider coverage or add weak references/root dropping.
Unresolved, unregistered or additional user iterator protocols remain positioned
conversion boundaries; this does not add a universal iterator object or VM.

Canonical dict.update supports typed dict/defaultdict receivers, including stored
builtin bound methods, zero/one positional source and named keyword entries.
Actual builtin mapping sources preserve the dedicated merge/preallocation policy;
self-update is a no-op before keyword processing. Pair iterables use their actual
outer cursor without an outer length-hint callback, and mutate incrementally.
Fixed tuple/list rows, including canonical `NamedTuple` records, use builtin
storage; dynamic homogeneous tuples and proved
builtin iterator rows are checked after full row materialization. Wrong row lengths
retain the original pair index, and builtin unhashable keys raise the dictionary
key error after earlier writes. Receiver identity precedes all argument effects;
arity errors occur after explicit argument evaluation. Mapping borrows do not
cross source iteration, hint callbacks or mutable-value observations. Original key
representatives and shared value handles remain intact. Counter.update keeps its
existing additive operation and is not treated as inherited dict.update.

A noniterable row raises `TypeError` when reached. Its zero-based row note
appears separately in the traceback, leaving the exception message and earlier
writes intact. Custom mapping keys/attribute protocols, custom inner-row
materialization, and reading `__notes__` remain positioned boundaries.
Finite mapping/pair source alternatives select their acquisition protocol
before updating the destination. A stored `Counter.update` retains its
original Counter and uses the same additive mutations as a direct call.
Keyword mapping expansion retains its separate boundary.

Canonical dict.pop accepts one query key and an optional positional default on
typed dict, Counter and defaultdict owners. Stored builtin method references
retain the existing receiver/lookup identity rules. The original receiver and
all supplied key/default/keyword expressions are captured before binding, hashing
or removal. The live empty-owner check precedes hashing, so even an unhashable
query takes the missing/default branch when storage is empty. Missing keys raise
KeyError unless an explicit default was supplied;
Counter/defaultdict pop does not use __missing__ or a missing-key factory.
Builtin compatible numeric/tuple queries, original value identity, default alias
identity and admitted unhashable-key errors are retained. A single closed owner
borrow removes the canonical index and moves the actual stored value through the
existing deletion helper, including logical position tombstones. The borrow ends
before the result is observed. Immediate framed calls allocate no bound-method
wrapper. Unproved constructor origins and custom/floating hash protocols remain
positioned diagnostics. This capability does not add arbitrary mapping subclasses
or keyword/default mapping expansion.

## Dictionary physical storage and copies

Positioned dictionaries compact their physical payload slots and hash index at
actual Python logical resize events. Cursor positions still refer to the Python
entry log, including retained holes and the distinct `dict.copy` and constructor
copy policies. Ordinary dictionaries without observable cursors also reclaim
vacant physical slots on insertion once vacancies reach the live population;
this is an amortized storage density rule, independent of source names or input
sizes. Clearing a dictionary releases its slot arena and index capacity.

Dictionary copies allocate the destination directly from live rows. They retain
the actual original key and canonical-key representatives, clone the source
hasher, and preserve shared mutable payload handles. Sparse physical sources do
not first clone their historical slot arenas or hash-table capacity. The typed
canonical query used to locate the retained canonical key is compiled from the
registered builtin key layout; no source hash/equality callback is introduced.
Copying keeps an immutable source borrow, without adding a mutable borrow
requirement to read-only contexts. Structural reservations and size arithmetic are
checked before physical remapping commits; existing payload clone contracts
and unsupported finalizer/custom-key boundaries are unchanged.

Dense typed dictionary copies reuse a fallibly preallocated standard-library hash table when its live-sized capacity matches a table with no key erasures since its last rebuild. Deletion and pop invalidate that certificate in every entry layout; the dense carrier exposes no mutable `Vec` dereference and unregistered structural operations fail to compile; otherwise copies rebuild from current live entries. Proved builtin `Copy` key/value carriers use an explicit bulk slot operation after fallible allocation; owned payloads keep their shallow `Clone` behavior. Structural allocation failures remain checked before copying, and unpositioned copies do not traverse unused cursor metadata.

The bulk path uses standard `HashMap::clone_from` only after this capacity proof; the minimum supported Rust 1.85 hashbrown implementation and the tested toolchain reuse equal-bucket allocations. The public `Clone` API alone does not promise future implementation allocation behavior. Tests check that the copy performs only the fallible structural allocations, with allocation fault injection and zero repeated key hashes. Histories that fail the certificate or live-capacity equality are copied by live entry lookup, including the dense carrier, without scanning historical hash-table capacity.

Dictionary copy paths with proved builtin `Copy` key/value carriers can bulk-copy their initialized entry slots after fallible destination allocation. This proof includes fixed-width integers, bool, float, None and recursively plain tuples or nullable values; BigInt and owned/reference carriers retain shallow `Clone`. The explicit Rust helper is `Copy`-bounded, requires an empty preallocated destination, and initializes its length only after the nonoverlapping copy. It preserves the shared dictionary history/index algorithm and does not rely on the standard library treating generic derived `Clone` as a trivial copy.


Canonical `itertools.count` has a concrete lazy numeric cursor for builtin
integer, boolean and binary64 start/step values, including finite alternatives.
Aliases, saved constructors, shared partial consumption, keyword binding and
argument effects retain their Python ordering. Boolean starts follow the
canonical integral unit-step normalization; otherwise the first yielded value
retains its original builtin type before ordinary numeric addition. Each pull
computes and stores the following value before returning the current one, so
numeric conversion failures retain their original pull timing. Fixed-width
steps use the selected wrapping integer contract. The cursor composes with
`next`, `islice`, `zip`, `map`, `filter` and ordinary loops without collecting
an infinite stream. Custom numeric slots and complex count state retain
positioned diagnostics; no universal numeric object or VM fallback is added.
The cursor display renders its current numeric state as `count(value[, step])`,
including nested container display and alias reads after partial consumption.


Canonical `itertools.starmap` uses the shared typed source cursor and captured
callable ABI. Exact builtin/named tuple rows pass their actual fields to the
compiled callback. Runtime-length builtin list, immutable tuple-sequence,
range, str and bytes rows use the common expanded-call signature binder,
including defaults, variadic arguments and original arity errors. The row is acquired and expanded before
callback binding; source/callback effects and partially consumed aliases keep
their original order. Mutable argument handles retain sharing, and callback
invocations hold no source or row storage borrow. Empty sources never invoke
or validate an otherwise unused callback. Original source functions, lambdas,
registered bound methods and admitted fixed-signature builtin/member callbacks
keep their existing typed call capabilities. The shared runtime-arity builtin
limits and additional custom row conversion protocols remain positioned
diagnostics. No execution backend or universal argument-value interpreter is
introduced.
Captured math callbacks keep their own result cells at the actual pull demand,
so stored `map` and class-frame collectors do not alias their result container
with the callback's numeric/bool result. Immediate math operations retain their
existing cell factory when no callback factory is supplied.

Native `decimal.Decimal` accepts text and builtin integers and supports
addition, subtraction, multiplication and comparisons with Decimal or
integer operands. Arithmetic uses the default 28-digit half-even context
and retains scale and signed zero. Other decimal arithmetic, custom
contexts, and direct decimal exception-class imports remain diagnostics.
