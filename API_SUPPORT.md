# Standard-library API support

Exact boolean singleton `is` / `is not` comparisons retain native bool
values and the bool/int tag of finite numeric alternatives. `True` and `1`
remain distinct objects even when they compare equal. Ordinary native chains
capture each operand once and preserve short-circuit evaluation, including
mixed equality/ordering operators. The framed path uses the same singleton
proof. General integer-object identity, including two alternatives that may
both hold integers, remains a positioned diagnostic.

This is the inventory of API implementations retained in the internal runtime.
It is not the current public direct-Rust support list. The CLI and `transpile()`
never select that runtime after direct lowering fails. A listed API without
direct Rust lowering produces a positioned `E006` diagnostic.

Restoring the required module APIs through direct generation remains unfinished
work. The implementations and their acceptance tests are retained; this
inventory and strict diagnostics do not establish completed compatibility or a
green full suite. See [COMPATIBILITY.md](COMPATIBILITY.md) for the public boundary.

Current direct module coverage includes proved immutable scalar and tuple
elements in `collections.deque` in all integer modes, with bounded queues and
the named methods described in
[COMPATIBILITY.md](COMPATIBILITY.md), plus
`sys.stdin`/`sys.stdin.buffer` `read`/`readline`, including statically captured
reader aliases and local imports. This does not establish direct coverage of
the other `sys` APIs listed in the retained inventory below.
Linked module references also adapt `sys.setrecursionlimit` and
`sys.getrecursionlimit`, including saved references and direct imports. Replacing the standard
stream objects requires an unimplemented stream-object protocol and is rejected.

`os.read(0, n)` reads from the raw descriptor after bytes already prefetched
by buffered or text input. Those bytes remain visible to the buffered reader.

Canonical `sys.stdout.buffer.write` and `flush` support direct use and saved
aliases. Buffered writes accept bytes and bytearray. They preserve text
pending order and do not reinterpret raw bytes as UTF-8.

Canonical `sys.stdin.buffer.read1([size])`, `peek([size])` and
`readinto(buffer)` share the native byte buffer with ordinary reads.
The writable destination may be a `bytearray` or its contiguous writable
`memoryview`. Direct methods and statically captured aliases are supported.

Complex `value.__abs__()` uses the native complex magnitude and overflow behavior.

Canonical `sys.set_int_max_str_digits(maxdigits)` and
`sys.get_int_max_str_digits()` have typed-frame adapters, including captured
references and the setter's `maxdigits` keyword. API-using programs share a
default 4300-digit limit, accept zero to disable it, and enforce the 640-digit
minimum and C-int argument range. Parsing and supported fallible BigInt
formatting use that state; see the remaining observer/default-path boundaries
in [COMPATIBILITY.md](COMPATIBILITY.md).

`fractions.Fraction` has typed constructors for integers, booleans, finite
floats and existing fractions. It supports numerators and denominators,
comparison and basic arithmetic with real values, conversions through `int`,
`float`, `bool`, `str` and `repr`, and `abs`. String constructors and custom
rational conversion protocols have positioned diagnostics.

Direct `functools.singledispatch` supports a typed source fallback, explicit
builtin-class registrations, and source functions annotated with an unshadowed
builtin class. Saved wrappers and registration callables share live updates.
User-defined registration classes, virtual ABCs, union registrations, `.dispatch`
and `.registry` remain positioned diagnostics on this path.

Canonical `enum.IntEnum` supports module-level classes whose members have
integer literals or aliases to earlier members. Member attribute reads,
integer lookup, identity, numeric operations and text conversion are typed.
Custom Enum class bodies and the functional constructor remain positioned.

Reading `__annotations__` on a uniquely identified module-level source
function in its defining module supports original lazy annotation expressions
and postponed annotation strings. Replacing the metadata dictionary and
reading `__annotate__` remain positioned.

Linked source modules support deleting ordinary attributes and testing their
presence with a literal name through `hasattr`. Module metadata and custom
`__getattr__` fallback require separate protocols.

`getattr`, `hasattr`, and `setattr` accept literal names of ordinary typed
source-instance fields. `getattr` supports the optional eager default.

A retained source-instance `__getattribute__` can intercept a typed access.
`__getattr__` handles missing ordinary fields. Combined hooks and fallback
after a failing descriptor retain positioned diagnostics.

Source objects retained in class attributes can implement `__get__`. The
concrete class and optional instance are passed to the descriptor method.
Retained source descriptors can implement `__set_name__` during class publication.

Canonical `abc.ABC` and `abc.abstractmethod` support ordinary source methods,
inherited abstract requirements, and concrete subclass overrides.

`typing.NamedTuple` field annotations accept proved builtin generic aliases
and unions such as `tuple[int, ...]` and `int | None`.
Ordinary source methods can be called directly on a typed record in its
defining module.
Direct `_replace`, `_asdict`, and `_make` use native record, dictionary,
and typed iterable operations.
Literal functional `typing.NamedTuple` and `collections.namedtuple`
assignments create typed nominal records.
Typed calls accept `**` keyword dictionaries with literal string keys.
Dictionary displays accept `**` unpacking of typed ordinary dictionaries.
`operator.length_hint` accepts typed containers, supported cursors, and
ordinary source length hooks.

Canonical `typing.TypedDict` class declarations with annotation-only fields
construct ordinary dictionaries. Literal `total` flags and single-base
TypedDict inheritance keep their constructor behavior. Annotation types
do not coerce dictionary values.

Ordinary dictionaries accept a homogeneous source-instance key family with
default identity equality and a default or constant integer hash.
Homogeneous typed sets accept source instances with default identity equality
and hashing for construction, membership, updates, copying and equality.
Address-dependent traversal and custom source hashes still need set adapters.

Canonical `struct.pack`, `struct.unpack`, and `struct.calcsize` accept
literal layouts with an explicit standard byte order. Packing and unpacking
cover fixed-width integers, booleans, padding, and fixed-length byte strings
over bytes and bytearray buffers.

Canonical `atexit.register`, `unregister`, `_clear` and `_ncallbacks` have direct typed
shutdown lowering for proved source/builtin callbacks and owned retained data.
It preserves LIFO snapshot semantics, late global reads, exit status and
unraisable callback error continuation. The named lifetime and API boundaries
are documented in [COMPATIBILITY.md](COMPATIBILITY.md).

Builtin `input()` sends pending stdout before reading, including when stdin
is a regular file. Empty output buffers require no write.

`iter(callable, sentinel)` uses a lazy native cursor for typed nullary
callables, including bound standard input methods. Sentinel equality or
`StopIteration` closes the cursor. Other invocation errors propagate.

Canonical `sys.stdout.write(str)` and `sys.stdout.flush()` support direct calls,
`from sys import stdout`, saved stream/method references, source parameters,
closures and registered callable consumers. They share the buffered output,
preserve argument/binding/type-error order and return character counts or None.
On a terminal, stdout text writes containing a carriage return or line feed
flush the shared buffer. Redirected stdout keeps its buffered behavior.
Counts use the selected ASCII/Unicode string mode. Binary output, replacement
streams and additional stream protocols remain explicit native boundaries.

Immediate integer-map consumers of canonical zero-argument text/binary
`readline()` reuse the buffered line through parsing and preserve raw-byte,
newline, EOF and error order. Proved reader aliases share this path. Stored
maps and callbacks keep their owned input snapshots; sized reads keep their
existing adapters. No input view escapes, and `readline()` still does not flush
pending output implicitly.

Source functions using statement `yield` can supply typed native iterators to
ordinary consumers. Creation defers the body, arguments/defaults are captured
once, globals remain live at pulls, and aliases share the suspended cursor.
Builtin-container/numeric frame storage and structured native loops are
supported. Delegation, injected resumption/cleanup, lexical captures, opaque
retained payloads and recursive resume regions remain explicit diagnostics;
this is not full generator-protocol coverage.

Direct source `__iter__` methods returning registered native cursors serve
builtin consumers, comprehensions, unpacking and supported collection/iterator
constructors. Their cursor identity, sharing and evaluation order are retained.
Owned source-instance generator captures are supported with lifetime checks;
manual `__next__`, alternate descriptors and unsafe captures remain diagnostics.

Source sequences exposing `__getitem__` without `__iter__` also work through
forward iteration, list and tuple construction, and fixed or starred
unpacking. Existing cursors retain their position and use the original
length callback when a consumer requests a hint.
Direct ordinary source `__len__`/`__bool__` callbacks support explicit length,
builtin bool, conditions and boolean operators, including strict bool results,
negative/overflow length errors and original callback effects. List/sorted
construction preserves original-owner length hints and their TypeError-only
suppression. A noniterable alternative in `iter(source)` raises before `list`
or `sorted` requests a cursor hint. Tuple construction follows the returned
cursor. User `__index__`
results, inherited slots, alternate descriptors and user `__length_hint__`
remain explicit diagnostics. Source `__reversed__` returns the actual callback
result once, retaining its identity without an extra iterator-result check.
Absent an explicit hook, source `__len__` and `__getitem__` supply a shared
reverse cursor with checked length, lazy indexed reads and observable
length-hint callbacks for list construction, sorted and list extension.


Builtin list reads accept original source `__index__` methods returning integers.
The receiver is captured before index conversion. Other index-consuming APIs
that need a source callback retain their positioned diagnostics.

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


Builtin list slice assignment supports insertion, replacement, removal and
extended slices through captured original targets. RHS expressions precede
receiver/bound expressions; bound expressions run left to right before step,
start and stop conversion. Zero steps fail before lower-bound conversion.
Scalar slice writes retain the original RHS list and read its current contents
after bound callbacks, before mutating the target.
Registered iterable RHS values are fully materialized before mutation, keeping
self-assignment snapshots, shared element identity, callback mutations and
partial exceptions. Normalization uses the receiver length after iteration;
extended slices check replacement length before storing elements. Checked
remaining-size hints handle actual forward/reverse range cursors without
calling the original source object's `__len__`.

An immediate generator expression passed to canonical `list.extend()` is
consumed in the current binding context. Each produced item is added before the
next pull, so a later exception leaves prior additions in place.

Augmented slice references capture the original receiver and bounds once;
addition accepts the usual typed list-extension inputs, including tuples and
ranges. Integral repetition is supported. Custom bound `__index__` and
escaping generator expressions retain specific diagnostics. Finite builtin list index alternatives preserve
runtime type errors; fused augmented stores require an integral index, and an
uninhabited target read stops before RHS evaluation.

Retained ranges support ordinary and extended slicing, including negative
steps, nested slices and counts larger than `usize` or signed machine indices.
The adapter uses exact structural counts and preserves the selected integer
policy for source values and bounds. In fixed-width modes the composed range
start, stop and step must remain representable: otherwise slicing raises a
positioned `OverflowError`, including endpoint alignment for empty/full slices.
BigInt mode composes these fields exactly. Range iterators remain distinct
from range values and do not gain a slicing protocol.

Fixed-target unpacking of finite builtin list/tuple alternatives uses an exact
length check and Rust local snapshots, releasing temporary list leases before
target stores and retaining shared mutable elements without iterator allocation.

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

Proved bounded primitive remainders in i128 mode can use i64 remainder
instructions while retaining the selected integer policy and both operand
evaluations. Exact pre-modulo bounds are required; guards invalidated by
assignments/callbacks and unproved or wider values retain native i128 arithmetic.

Source `__str__`/`__repr__` methods and plain same-class aliases have native
callback paths for printing, string/repr conversion and supported formatting.
Positional expansion in `print(*items)` invokes the same display callbacks for
each argument.
Argument evaluation, partial output, mutation and errors keep Python ordering;
list/dynamic-tuple display releases borrows around callbacks and guards repr
recursion. Unsupported publication/descriptor cases, custom mapping/deque repr
callbacks and recursive tuples lacking stable identity remain diagnostics.

Direct source `__contains__` methods support `in`/`not in`, including builtin
returns and source-instance `__bool__`/`__len__` results, callback effects and
chained comparisons. In the absence of `__contains__`, typed source
`__iter__` cursors support identity-first membership scans.
Nonfunction or replaced special slots remain positioned.


Ordinary source `__getitem__` and `__setitem__` methods support indexed reads,
stores and augmented assignments through direct typed callbacks. Receivers and
keys are evaluated once; augmented assignment captures the original getter
value before the right operand, then stores through the original receiver and
key. Shared returned rows retain alias identity. Unsupported descriptors,
replaced slots, custom slice keys and deletion retain positioned diagnostics.

Indexed reads through a finite choice of dictionary and builtin sequence
storage use the selected receiver's key or index rules. Returned mutable
elements retain their aliases, and missing keys preserve mapping behavior.
Indexed deletion can select among native dictionary, list, array and
bytearray receivers, validating the key against the selected container.


Canonical `float.fromhex(text)` returns a binary64 float with
round-to-nearest, ties-to-even, including subnormals. Invalid syntax raises
`ValueError`, overflow raises `OverflowError`, and non-text arguments raise
`TypeError`. Canonical class aliases are accepted.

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
Custom/floating key protocols and mixed nonmapping receivers retain specific
diagnostics.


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

`array.pop(index)` checks each possible builtin index type at runtime.
An explicit `None` raises `TypeError`, and a valid integer index removes the
item from the shared array.
`array.extend()` resolves the actual typecode of each array operand.
Matching typecodes extend the original typed buffer, including self-extension.
A mismatch raises `TypeError` before mutation.
Copying builtin list backing storage reserves the replacement vector
fallibly. `deepcopy` reads the original list without keeping a second full
temporary buffer, and equality of element references still follows the
copy memo. An unsuccessful backing allocation raises `MemoryError`.

Plain source instances without copy or reconstruction hooks can be shallowly
copied with a new identity and shared field values. Deep copying native
builtin field values uses one memo so shared list fields retain their aliasing.

Canonical `copy.copy()`, `copy.deepcopy()`, and explicit array copy methods
build independent packed buffers. Nested deep copies preserve references to
the same copied array within the result.

Canonical `copy.replace(record, **changes)` supports generated source and
functional NamedTuple records. It preserves the nominal record class and
shallow field references, while allowing supported replacement field types.
Unknown fields and malformed argument bindings raise `TypeError` after argument
evaluation. Dataclass and arbitrary `__replace__` dispatch require separate
support.

Canonical `copy.deepcopy(x, memo)` and `copy.deepcopy(x, memo=...)` can share
an initially empty builtin dictionary across calls. Repeated copies of the
same source reuse its snapshot, and the memo keeps originals alive to preserve
identity. The supported copy graphs include native lists, packed arrays,
shared runtime tuples and atomic leaves. The memo may be aliased or cleared
with `.clear()`. Reading or manually changing memo entries, custom memo
mappings, recursive graphs, and inline tuples holding mutable fields require
separate native storage support.

Known failing builtin subscripts have no normal result in native flow analysis.
Eager tuple construction and ordinary assignment retain the original evaluated
prefix and error, then omit unreachable stores/statements. Point facts are
recomputed when inputs widen; Python `None` remains a real value. This does not
resolve every recursive or temporally changing container type constraint.


Writable bytearray `memoryview` objects support integer reads and writes,
length and release, and share live backing storage. A live export
prevents resizing until it is released.

`bytearray.count()` searches nonoverlapping matches within optional
bounds using builtin integer or buffer patterns. It borrows the live
receiver and scans single-byte patterns without an allocation.

`bytearray.find()`, `rfind()`, `index()` and `rindex()` use the same
bytes search over the live buffer, with optional bounds, integer or
buffer patterns and the `subsection not found` error.

Bytes and bytearray `decode()` accept literal UTF-8 aliases with
`strict`, `ignore` or `replace`, and literal ASCII aliases with
`strict`. Bytearray decoding reads the live buffer at invocation.

`bytes.maketrans` and `bytearray.maketrans` build 256-byte tables from `bytes` or
`bytearray` inputs. Other buffer exporters remain positioned diagnostics.

Canonical `bytearray` values use a distinct shared `Vec<u8>` carrier. Empty,
integer-count, bytes/bytearray-copy and admitted integral-iterable constructors,
index reads/stores, read slices and contiguous/extended slice assignment retain
byte validation, sharing and Python evaluation order. Slice RHS values are
materialized before mutation, and bounds use the receiver length after source
callbacks. Repetition, concatenation, append, bytes/bytearray extend, clear, copy,
reverse, forward/reverse cursors and builtin display/numeric consumers are
supported. Immutable bytes repetition uses the same checked size rules.
`bytearray.resize()` truncates or zero-fills the original buffer. Its
signed-size conversion and argument validation follow Python 3.14.
Bytearray concatenation and in-place concatenation accept supported
numeric array buffers as packed platform-native bytes. In-place writes
retain aliases and avoid materializing an intermediate buffer.
`bytearray.startswith()` and `endswith()` work with builtin bytes,
bytearray, array buffers and ordered tuple candidates. They accept
builtin optional bounds and support saved methods and descriptors.
Bytearray membership accepts integer needles and supported bytes, bytearray
and array buffers, with Python validation and borrowed-slice searches.
Bytearray slices support `+=` with supported buffers and `*=` with integers.
The original target and bounds are captured once, and writeback normalizes
the bounds against the buffer length after RHS effects.
Encoding overloads, custom indices, external buffer exports, slice deletion,
generic iterable extend and generator-expression collectors
remain explicit diagnostics. Source generator-function iterables use the
existing typed cursor.

Sets and dictionaries that store fixed and runtime-length tuples use a
shared canonical hash key layout for both. An equal insertion retains
the first source key object.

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

Typed dictionaries probe equal fixed and runtime-length tuple keys across
layouts for subscription, membership and `get(key, default)`. A fixed tuple
probe against runtime-length keys uses borrowed stack storage.

Runtime-length tuple needles support membership checks in fixed tuple
containers using the same typed equality as direct cross-layout comparisons.

Fixed tuples of known builtin classes support `in` and `not in` with
builtin class objects, including finite `type(value)` alternatives and
retained builtin class aliases.

Canonical one-argument `type(value)` returns actual native class objects for
registered value kinds, including builtin classes and retained source-instance
class definitions. Class aliases, callbacks, finite alternatives and class-name
rebinding retain identity. Registered constructors use their existing typed call
adapters when invoked through a returned class. Stored builtin classes remain
callable through class and instance attributes without an implicit receiver.
PEP 604 unions of supported builtin classes and `None` can be retained and
passed to `isinstance` and `issubclass`. They expose ordered arguments,
origin, parameters, their metatype, display and identity.
Module-level class declarations publish their exact current class binding.
Constructors capture that binding before evaluating arguments, and existing
instances keep their class when the public name is rebound.
In the main module, a top-level class-syntax `NamedTuple` instance exposes
its original class through `type(value)`, including after rebinding its name.
Three-argument dynamic class construction, unregistered metatypes/constructors,
unproved source-class holders, unsupported class metadata and builtin
class-object address observers retain positioned diagnostics.

Native real/complex power results support addition and subtraction with builtin
int/bool/float and complex leaves. Both source operands evaluate before ordered
numeric conversions, including BigInt conversion errors. Finite real/complex
alternatives retain their actual runtime result. Typed complex powers and
ternary `pow` errors preserve actual builtin dispatch order. Official complex
literals, unary signs and `abs` retain binary64 component semantics, including
signed zeros, infinities and finite norm overflow. Closed complex values can be
retained in supported `atexit` arguments/defaults/lexical cells without GC
edges. Constructor calls, equality/identity, other complex arithmetic and
nonempty numeric formatting remain explicit boundaries.


Fixed-module star imports bind the original source export values into the actual
importing namespace. Declared public names preserve runtime presence, so absent
conditional exports do not overwrite existing bindings. Protected literal
`__all__` sequences retain order, duplicates, private names and partial-binding
errors; package from-lists preload children before importer bindings. The
original AST nodes and official scope owners are retained. Computed/observably
mutable export sequences, module attribute hooks, undeclared late public exports
and canonical modules lacking complete export inventories remain diagnostics.

Canonical `from math import *` binds the complete 62-name Python 3.14.4 public
inventory, including 57 actual callable references and the five binary64
constants. Saved aliases, overwrites and cached NaN identity are preserved.
Only reached implemented operations demand numerical kernels. Unsupported
calls name the actual `math` member; the full inventory is not a claim that
all 57 functions have native implementations. Namespace observers, dynamic
export changes and existing identity-aware numeric producer boundaries retain
positioned diagnostics.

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

Canonical `random` exports `seed` (integer, None, float, str and bytes), `random`, `getrandbits`,
`randrange`, `randint` and `shuffle` use shared native MT19937 state. Seeded
streams match the tested CPython 3.14 implementation; rejection sampling uses
exact structural values before public integer-policy normalization. Numeric
lists/arrays support shuffle. `choice` and `sample` (without `counts`) on
ranges, lists and tuples follow CPython's selection, including its set-size
threshold between pool swaps and rejection. Numeric seeds evaluate a supplied
version argument, including builtin containers. Other seed encodings, generator objects and
unimplemented exports retain explicit diagnostics; a partial adapter never
stands in for the module's complete star-import namespace.

Literal-proved while-loop conditions preserve their real normal exits. An
infinite loop with no reachable outer break does not invent an implicit `None`
return; nested breaks remain owned by their own loops. Loops omitted by a false
literal retain official unbound-local errors. Effectful/computed tests keep
conservative control-flow analysis.
An unreachable `return` after a proved exception or empty iterator pull does
not constrain the enclosing function's result.

Typed source frames support captured canonical stdin readers at deferred
callable sites, optional positional sizes and `from sys import stdin` aliases.
Size checks precede blocking reads. Binary reads retain raw bytes, and default
or closed literal UTF-8 `bytes.decode` calls can produce native text. Reader
keyword/invalid-arity call errors, custom size `__index__`, other codecs/error
handlers and some exception-only frame-selection cases remain positioned
diagnostics.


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
Immediate calls support explicit keywords, positional expansion, and
literal keyword dictionaries. Fixed tuple literals expand into typed
argument fields without materializing a bound method.
`isinstance` and its branch narrowing match subclass instances. Literal
`__slots__` can extend inherited instance storage. Subclasses that inherit an
instance dictionary can store additional attributes. A direct assignment to
an unlisted attribute of a fully slotted instance raises `AttributeError` at
the store. Duplicate, shadowed or
class-side slot descriptors, writes that replace an inherited method through a subclass,
`super()` in nested scopes or static methods, and multiple or dynamically
selected bases remain positioned conversion errors.

A subclass's own class data hides a base descriptor of the same name. Deleting
the subclass's own attribute exposes the next live base slot for class and
instance reads. An exposed property resumes its data-descriptor precedence.
Assigning an inherited ordinary class value through a subclass creates its own
slot. Deleting the name through a subclass with no own slot raises
`AttributeError`.

Class-body conditional statements can publish ordinary class fields using
the selected branch. Class-local reads preserve module fallback until a
field is assigned, and absent class attributes raise normally.

Writes and deletes through supported class references change the property slot
seen by pre-existing instances. Data descriptors take precedence over typed
instance fields, and deleting a slot can reveal an inherited property or
ordinary class value.

Property descriptors expose their stored `fget`, `fset`, and `fdel` values.
`__doc__` exposes the explicit constructor value or the original docstring of
a sealed source getter. Metadata writes and descriptor update methods remain
positioned conversion errors.

`copy.copy()` creates a separate position for a forward list iterator and
keeps its list shared. A shallow `zip` copy shares the input iterators and
retains strict mode.
Direct and saved builtin iterator `__next__` methods advance the same cursor as
`next()` and raise `StopIteration` on exhaustion.

Builtin `str` and `bytes` classification predicates and bounded searches
(`find`, `rfind`, `index`, `rindex`, `count`, `startswith`, `endswith`) can be
retained as bound methods or called as class descriptors. Invalid arguments
raise `TypeError` in Python evaluation order. Builtin `str` padding and affix
removal raise `TypeError` for invalid builtin arguments. Padding converts the
width before validating the fill. `list.index` accepts integral explicit bounds and
raises the slice-index `TypeError` for float, complex, str, bytes, and `None`.
Saved `list.__getitem__` methods retain their list and report invalid builtin
indices, including floats, at the call site. Builtin int, bool, float and str
also support explicit `__format__(spec)` calls. Ordinary source `__format__`
methods support inherited and captured alias bindings, f-strings, `format()`,
and the supported literal `str.format` and `str.format_map` fields. Implicit
formatting requires a string result, while an explicit method call uses the
source function's usual signature and result.
`tuple.index` and `deque.index` accept optional positional start and stop
bounds, including negative bounds.
Deque `append`, `appendleft`, `pop`, `popleft`, and `rotate` can be saved as
bound methods. Deque `count`, `index`, and `remove` support source equality and
detect structural mutation during comparison.
Deque maxlen rejects source instances without `__index__` with a catchable
`TypeError`. Explicit integer and float `__divmod__` calls use the builtin
slot, including `NotImplemented` for operands outside that slot.
`dict.fromkeys` can be saved or called through an instance. Direct calls
accept fixed tuple expansion and raise CPython's signature errors at runtime.
Sequence patterns collect starred fixed tuple slices into mutable lists,
including empty and mixed-type slices.
Sequence patterns keep unpacked references across value-pattern callbacks.
A wildcard star reads each needed index when its subpattern is reached.
Shared names in or-patterns commit only after the complete pattern succeeds.
Builtin dictionary patterns extract literal keys before testing their values.
Source-class patterns support ordinary instance data fields by keyword and
through a fixed literal `__match_args__` tuple, including inherited positions.

Canonical `vars(instance)` retains the ordinary source instance for live
lookup by a literal field name. Absent and deleted fields raise `KeyError`,
and fully slotted instances raise `TypeError`. General namespace mutation
and iteration retain positioned diagnostics.

`__name__`, `__qualname__` and `__module__` of a source class, read through the
class or through `type(instance)`, are constants of its class statement unless
the class body binds that name itself.
Plain source classes also expose their compiler-normalized `__doc__`, and
`__bases__` and `__mro__` retain the actual class objects of the known
single-inheritance chain.

Class-body fixed `import` and `from ... import ...` statements run module
initializers and bind class attributes in source order. Imports can be aliased,
used by reached defaults and inspected through the class namespace.

Typed source-class namespaces support ordinary nested classes and scalar/list
class data, including aliases, rebinding, deletion and instance-field precedence.
They retain the original scope owners and captured defining-module references.
Method descriptor replacement, arbitrary class metadata and metaclass protocols
remain explicit boundaries; see [COMPATIBILITY.md](COMPATIBILITY.md).

The direct linker bundles fixed-name user modules, packages and automatically
resolved `atcoder` source modules while retaining each original AST and scope.
An imported API compiles only when its own operations have direct lowering.
The original bundled `atcoder.fenwicktree.FenwickTree` constructor, `add` and
`sum`, `atcoder.scc.SCCGraph` construction/edge insertion/components, and
`atcoder.twosat.TwoSAT` construction/clauses/satisfiability/answers have standalone
differential execution coverage in all integer modes.
The unchanged bundled `atcoder.math` caller for `pow_mod`, `inv_mod`, `crt`, and
`floor_sum` also has standalone smoke coverage in all integer modes. This does
not establish exhaustive numerical coverage of those APIs.
Unchanged callers using `atcoder.dsu.DSU`, `atcoder.segtree.SegTree`, and
`atcoder.lazysegtree.LazySegTree` now also pass standalone differential smoke
checks in every integer mode, including callbacks and indexed operations.
These callers are not exhaustive coverage of each API's inputs or callbacks.
All 15 executable [upstream examples](https://github.com/not522/ac-library-python/tree/27fdbb71cd0d566bdeb12746db59c9d908c6b5d5/example)
also have standalone Rust execution coverage in every integer mode, including
both convolution examples, Modint, maximum flow, minimum-cost flow and suffix
arrays. Their original sources are imported without edits. This establishes
example coverage; other API inputs and callbacks can still need additional
core-language protocols. The integer convolution example uses CRT intermediates
wider than i64: i64 follows per-operation wrapping, while i128 and BigInt retain
the Python result for the tested inputs.

F-strings and canonical builtin `format`, `repr`, and `ascii` calls have direct
frame lowering for supported native values, including captured aliases.
Integer, binary64, and string fields support alignment, width, grouping,
precision, and the supported standard presentation codes. Dynamic format specs,
debug fields, `!s`/`!r`/`!a`, and field/spec evaluation order use the original
Python AST. Plain fields emit only the needed display helpers. Source-defined
format/display methods beyond the registered source hooks, complex numeric
formatting, and nonliteral `str.format_map` still require their own protocols.

Canonical `ord`, `bin`, `oct`, and `hex` calls have direct native lowering,
including saved aliases, callback arguments and class fields. `ord` accepts
single-character strings and single-byte bytes/bytearray. Radix calls accept integers and
booleans, including signed minima and BigInt magnitudes. `chr` accepts builtin
integers and booleans. A canonical `ascii(chr(value))` call also escapes lone
surrogates, including when either builtin is called through a proven alias.
Native text stores Unicode scalar values. Custom `__index__` objects still
require their own protocol.

Explicit-base `int(text, base)` and `int(text, base=...)` calls have direct
lowering for builtin strings, bytes and bytearray, including saved aliases, class fields
and multi-source `map` callbacks. Bases 0 and 2 through 36 support signs,
prefixes and underscores; invalid bases and literals retain Python errors.
Fixed-width results wrap at the selected width. ASCII parsing scans bytes;
Unicode mode uses the pinned decimal-digit and whitespace tables. Custom base
`__index__` objects, external buffer storage and CPython conversion
digit limits remain unfinished.

Ordinary assignment unpacking can store through named builtin dictionary
subscripts with proved key/value layouts. Unpacked values are captured
before stores and each subscript key is evaluated at its turn.

`set.remove()` and `set.discard()` raise Python errors for proved
unhashable queries. Builtin set or frozenset queries are treated as
misses when the stored key family cannot compare equal to them.

`bit_length()` and `bit_count()` on integers and booleans support immediate calls,
saved bound methods, and calls through the canonical `int` and `bool` descriptors.
Saved methods retain the receiver value. Calls evaluate supplied arguments before
CPython receiver, argument-count, or keyword validation. Observing the identity
or address-bearing display of saved bound bit methods has a positioned diagnostic.

`locals()` inside proved optimized source functions produces an independent
insertion-ordered snapshot, omitting unbound names and retaining the
identity of shared values. Captured/free cells and non-optimized
namespaces retain positioned diagnostics.

Builtin `min()` and `max()` check the positional minimum first, followed
by the two-keyword limit before validating keyword names.

In a single supported module, `globals()["name"]` reads the current
value of a typed lexical module binding. Missing keys raise `KeyError`, and
reading a mutable binding preserves its original identity.

Module `globals()` exposes the presence of annotation metadata installed
by the Python 3.14 prologue, including the future-annotations mode and
supported literal `exec` execution. Metadata value observation and mutation
remain positioned diagnostics.

An unguarded irrefutable match case closes the remaining control-flow path.
Guarded patterns may fall through with their already captured names.

Literal `if` conditions with a proved truth value contribute only the
reachable branch to type and return inference. Python lexical binding
ownership still covers declarations anywhere in the function.

Typed iterator alternatives can combine an iterable with an existing cursor.
Only the selected iterable constructs a new cursor, and a selected existing
cursor retains its position and identity.

For loops over proved nonempty builtin literals or constant ranges omit the
zero-iteration edge. Break, continue and normal exhaustion remain distinct.

A loop over a closed, never-populated builtin list preserves evaluation of
its iterable and runs its else suite. This also supports bundled ACL
`MCFGraph.flow` and `MCFGraph.slope` before arcs are added.

Literal string percent-format templates support named directives on native
builtin dictionaries. Each directive reads its key when reached, including
repeated and parenthesized keys, and missing keys raise `KeyError`.

Positional percent directives convert operands in order. Missing arguments
are reported at their directives and extras after the earlier conversions.

Literal text and numeric ASCII bytes percent formats accept starred width and
precision for integer directives. Width, precision, and value consume operands
in that order. Negative width left-aligns, negative precision means zero, and
the integer and range checks follow CPython. Starred non-integer directives
remain outside this native path.

Literal percent directives accept a single ignored `h`, `l` or `L`
length modifier ahead of their conversion type.

Module and instance `choice` select directly from a native `range`, with
the same random draws and length checks as CPython.

Canonical module `random.sample` and `Random.sample` accept fixed tuples,
retaining the selected objects and the native draw order. The optional
`counts` accepts typed integer lists and tuples.

Builtin `map` and `zip` check the keyword-count limit before keyword names,
and retain evaluation of all supplied argument expressions. Runtime positional
expansion in `zip(*iterables, strict=flag)` evaluates the truth of `flag` once
before constructing the cursors and checks for unequal lengths as items are
requested.

Canonical `int.__round__`, `float.__round__`, and their bound methods use
the existing ties-to-even kernels. The methods can be retained and invoked
later. Receiver checks precede signature checks. Supported source
`__index__` methods run only after binding succeeds.

Builtin `divmod` supports captured integral/boolean calls in every integer mode,
binary64 pairs in every mode, and mixed integer/binary64 calls in fixed-width
modes. It shares quotient/remainder kernels with the arithmetic operators.
Mixed BigInt/binary64 and custom operand special methods remain unfinished.

Builtin `pow` accepts positional expansion of fixed tuples.
It has direct captured/frame lowering for integral three-argument
calls, including modular inverses, signed moduli and keyword binding. Supported
two-argument integral calls accept dynamic and negative exponents. Nonnegative
exponents return integers; negative exponents return binary64 values, including
zero-to-negative and integer-to-float overflow errors. Binary64 bases with
integral exponents return binary64 and preserve overflow and signed-zero behavior.
Floating exponents accept builtin int/bool/float bases and return a finite
binary64/complex alternative. Print, string/repr conversion, truth testing and
int/float conversion errors observe the actual result. Other complex arithmetic,
comparison and nonempty numeric formatting remain positioned boundaries; see
[COMPATIBILITY.md](COMPATIBILITY.md).

Resolved integer calls to `math.gcd`, `lcm`, `isqrt`, `factorial`, `comb`, and
`perm` also have direct helpers. The following list APIs have direct typed
lowering with the payload, storage and evaluation-order limits documented in
[COMPATIBILITY.md](COMPATIBILITY.md):

Builtin `list.insert` and `list.remove` also share the owned/shared sequence
lowering. Both preserve receiver and argument order; insertion checks signed
indices and allocation size, while removal uses existing equality adapters and
reports the missing-element `ValueError`. Custom equality/index protocols,
floating-object identity and cyclic ownership remain explicit boundaries.

| Module | Direct APIs | Remaining requirements |
|---|---|---|
| `heapq` | `heapify`, `heappush`, `heappop`, `heappushpop`, `heapreplace`, and all five `_max` counterparts, including source ordering and builtin sequence keys; `nlargest`/`nsmallest` with captured keys; lazy `merge` | callable merge keys, nested source-object sequence keys |
| `bisect` | `bisect`, `bisect_left`, `bisect_right`, `insort`, `insort_left`, `insort_right` with checked bounds and captured `key` callbacks | Arbitrary sequence protocols, custom/fallible comparisons |

Canonical heap/bisection imports also work in typed class, closure and linked
module frames, including saved member aliases and shared list fields. Ordinary
vector-only programs keep their direct path. Bare float heaps work in all integer
modes; mixed BigInt/float ordering still requires implementation. Frame bisection
retains keyword evaluation order, checked bounds and per-visited-element builtin
ordering errors. Keys may be captured source functions, closures, lambdas, builtin adapters or
bound source methods. Search transforms only visited existing elements; insertion
computes the new item key once, then retains the original inserted object.
Callbacks run without a list borrow and preserve live element mutations.
Custom index/sequence/ordering protocols and native-member
starred calls remain positioned diagnostics.

`nlargest` and `nsmallest` retain O(k) scored entries for bounded selection and
use O(n log k) work, followed by ordering at most k retained entries. Count one
uses a live source; a count at least a proved builtin length snapshots input
before calling keys. Source functions, closures, lambdas, builtin references and
bound methods preserve callback order and original mutable payload identities.
Builtin float scores and float-containing list and tuple scores preserve
Python NaN comparisons and input order for ties. A count equal to one,
including `1.0`, takes the live single-item shortcut. Other supported
builtin counts preserve the reached comparison, range or slice error. A
full-sort shortcut completes iteration and key calls before checking the
slice bound. Source-defined count comparison and index hooks require
additional adapters.

The frame path also stores typed `iter`, `filter`, multi-source `map` and `zip`
objects, including the `strict` keyword, captured callbacks, shared cursor
aliases, and list/reduction consumers. Builtin list, fixed tuple, range, text
and byte sources have adapters. Custom iteration protocols and cyclic ownership
still require implementation; this does not establish complete builtin object
compatibility.

After type/call analysis proves canonical `int`, a direct `map` source from
builtin text/bytes `split` or `rsplit` retains the immutable input and an eager
word-position snapshot. Pulls parse borrowed word slices, avoiding per-word
string allocations while preserving delayed conversion errors and shared map
cursors. Captured callback aliases, separator/maxsplit effects and Unicode
character boundaries retain their ordinary semantics. Saved mutable word lists
use their live list cursor. Ordinary integer-word collectors report the original
invalid literal with its base and Python representation through a cold error
path.

Immediate frame `list(map(int, ...))`, captured canonical `list` aliases and
checked unpacking share the borrowed word collector. Final lists receive parsed
integers directly. Unpacking converts the extra item before reporting excess
values and completes all checks before storing targets. Invalid literal displays
use Python's 200-character representation limit, and errors from multiline
consumers retain the consumer's original source location.

Frame `str.split`/`rsplit` and `bytes.split`/`rsplit` accept optional `sep` and
`maxsplit`, including keywords, `None` whitespace splitting and checked signed
index-size bounds. Borrowed cursors preserve receiver/argument evaluation order
and materialize one shared typed list. ASCII uses byte whitespace scans; Unicode
uses character boundaries, while bytes retain their separate whitespace set.
Custom `__index__` and bytes-buffer objects still require protocol adapters.

Frame `str`/`bytes` `strip`, `lstrip` and `rstrip` accept optional character sets
or `None`, including ordinary `readline().rstrip("\n")` and binary line readers.
They preserve receiver/argument order, Unicode versus bytes whitespace, and
positioned argument errors. Custom bytes-buffer objects need their own adapter.

Frame `str.replace` and `bytes.replace` support old/new values and optional
counts, including empty patterns, Unicode character boundaries, exact argument
errors and captured evaluation order. Text accepts the `count` keyword; bytes
keeps its positional-only signature. Byte matching uses a linear prefix-table
algorithm, with checked output sizes and no intermediate match-position list.

Frame text/bytes `find`, `rfind`, `index` and `rindex` support optional clipped
start/end bounds, empty patterns and integer byte needles. Unicode results use
code-point indices through the existing cached boundary table; ASCII uses byte
offsets. Byte searches use linear forward/reverse prefix matching and stop at
the first match in the requested direction.

Frame `str.count` and `bytes.count` support nonoverlapping occurrences, optional
clipped start/end bounds, empty patterns and integer byte needles. Counts reuse
cached Unicode windows or ASCII byte scans; multi-byte patterns use a linear
prefix matcher. Existing simple text-count and input-parsing paths remain static.

Typed frame `for` loops accept raw text and bytes through shared source cursors,
including finite source alternatives and `enumerate`. Text yields characters
in the configured ASCII/Unicode mode; bytes yield integers. Captured immutable
owners survive local or field rebinding during the loop. Ordinary static text
loops retain their existing path.
Canonical `reversed()` and its captured aliases raise the CPython signature
errors after evaluating all explicit arguments.

Frame `str`/`bytes` `startswith` and `endswith` support clipped positional
bounds, individual patterns and fixed or runtime tuples of patterns. Tuple
matching stops at the first match, including lazy errors for later invalid
members. Queries borrow the selected native window without copying its text.

Typed frame dictionaries and sets have shared native storage, including
ordinary mutable aliases, dictionary values and class fields. Direct adapters
cover literals/comprehensions, `dict`/`set` constructors, dictionary subscripts,
`get`, `setdefault`, shallow `copy`, set `add`, length/truth/membership and
order-insensitive `sorted` set consumption. Live dictionary `keys`/`items`/
`values` views and checked shared cursors support iteration and the same
materialization/reduction consumers, including `tuple(iterable)`. Key and
item views support `&` with other key/item views, builtin sets and frozensets.

Observed string-set literals with a unique origin in the entry module can
retain CPython's seeded order, including CodeType intern reconstruction.
This path requires a fresh local CPython 3.14.4 metadata process at conversion
time. Unchanged or order-insensitive literals do not require that process.
The value
returned by `setdefault` retains the selected row's shared identity during
mutation and later iteration. `dict` and `defaultdict` constructors accept
typed two-item list and range entries. Key families
and the remaining deletion, view-operation and custom-protocol limits are documented in
[COMPATIBILITY.md](COMPATIBILITY.md).

`dict.update()` accepts a runtime choice between a native mapping and a
typed iterable of pairs. It applies keywords after processing the selected
source and retains earlier updates if a later pair raises. Noniterable rows
raise `TypeError` with a separate sequence-element note in the traceback.
Canonical two-field `NamedTuple` records also serve as pairs in mapping
constructors and updates, retaining shared field values.
Direct and captured dictionary `clear()` and `copy()` evaluate arguments
before reporting CPython's signature errors. A saved method keeps its original
receiver.

Canonical `collections.deque` constructors have a shared typed frame carrier for
function arguments/results, class fields and mutable aliases. Constructor
iterables/bounds, append/appendleft, pop/popleft, clear/copy, len/bool, maxlen,
identity, integer-indexed reads/writes/deletion and display are supported.
Augmented indexed assignment captures its owner/index once, loads before the RHS,
and checks the original index against the current deque when storing. Mutable
child handles survive shallow copy. Live forward cursors support `iter`,
collection/reduction consumers, `map`/`filter`/`zip`, comprehensions and source
unions. `extend`/`extendleft` preserve argument effects and snapshot an actual
self-extension; a saved iterator over the receiver stays live. Structural mutation
raises `RuntimeError` during iteration; indexed replacement stays visible.
Reversed cursors, search/ordering, saved builtin method aliases and custom index
conversion still require adapters. Ordinary unique-owner paths remain available.

Indexed assignment through a finite choice of list, deque and array keeps
the selected container's element representation, mutation rules and errors.

Native `collections.OrderedDict` accepts typed mappings and pairs. Its shared
`move_to_end` and `popitem(last=...)` use linked slots with average constant
time, including retained methods. OrderedDict views, live order-changing
iteration, and comparison between two OrderedDicts remain positioned
diagnostics in the native frame backend.

Canonical `collections.Counter` imports have a typed frame adapter, including
saved constructor aliases, integer-count iterable/mapping constructors, missing
zero reads, `get`, `copy`, `update`, `subtract`, `most_common`, `total`, and live
mapping views. `isinstance` recognizes the Counter class and its dict base.
`most_common(n)` uses a bounded native heap; it does not sort the whole mapping
for small or nonpositive integer limits. A float of `1.0` selects one item;
other float limits raise CPython's corresponding `TypeError`. Counter arithmetic, `elements`, general count
objects remain unfinished. See
[COMPATIBILITY.md](COMPATIBILITY.md) for admitted keys and exact boundaries.

Canonical `collections.defaultdict` imports use the same typed mapping storage.
Factories can be builtin `int`/`list`/`set` identities or captured compiled
functions, lambdas, bound methods and ordinary source classes. A missing
lookup binds a zero-argument call to the current factory. A failed initializer
propagates its error before the lookup inserts the missing key. Missing
indexing calls the current `default_factory`; `get` and `setdefault` keep their
ordinary dictionary behavior. Factory mutation, shallow copies, shared values,
live views, class fields, and typed initial mappings/pairs are supported.
Nonescaping generator expressions can supply initial pairs without an
intermediate list. General callable objects, subclass protocols and ownership
cycles remain diagnosed.

Module/function aliases use resolved identities. Positional `*` call expansion
supports compiled source functions and `print`, including nonescaping generator
expressions and shared dictionary views. Expansion into other native builtins,
module functions and constructors, and `**` mappings still need their adapters.
The tables below describe the retained runtime inventory, not additional direct
coverage.

## math

Direct `from math import pow` binds the floating-point math operation under
its original name, including when the builtin `pow` was used earlier.
Supported math float results retain their identity for mapping keys and
container comparisons, including newly produced NaNs.
Direct `fsum` consumes typed iterables of built-in real numbers and retains
compensated rounding and overflow checks. `nextafter` accepts built-in real
arguments and an optional keyword-only integer or `None` for `steps`.
`math.remainder` uses the nearest even quotient on halfway cases and
preserves signed zero, subnormal precision, and Python domain errors.

| API | Status |
|---|---|
| `acos` | Implemented |
| `acosh` | Implemented |
| `asin` | Implemented |
| `asinh` | Implemented |
| `atan` | Implemented |
| `atan2` | Implemented |
| `atanh` | Implemented |
| `cbrt` | Native platform math library |
| `ceil` | Implemented |
| `comb` | Implemented |
| `copysign` | Implemented |
| `cos` | Implemented |
| `cosh` | Implemented |
| `degrees` | IEEE 754 scaling, including infinity on overflow |
| `dist` | Implemented |
| `e` | Implemented |
| `erf` | Implemented |
| `erfc` | Implemented |
| `exp` | Implemented |
| `exp2` | Implemented |
| `expm1` | Implemented |
| `fabs` | Implemented |
| `factorial` | Implemented |
| `floor` | Implemented |
| `fma` | Implemented |
| `fmod` | Implemented |
| `frexp` | Implemented |
| `fsum` | Implemented |
| `gamma` | Implemented |
| `gcd` | Implemented |
| `hypot` | Implemented |
| `inf` | Implemented |
| `isclose` | Implemented |
| `isfinite` | Implemented |
| `isinf` | Implemented |
| `isnan` | Implemented |
| `isqrt` | Implemented |
| `lcm` | Implemented |
| `ldexp` | Implemented |
| `lgamma` | Implemented |
| `log` | Implemented |
| `log10` | Implemented |
| `log1p` | Implemented |
| `log2` | Implemented |
| `modf` | Implemented |
| `nan` | Implemented |
| `nextafter` | Implemented |
| `perm` | Implemented |
| `pi` | Implemented |
| `pow` | Implemented |
| `prod` | Implemented |
| `radians` | Implemented |
| `remainder` | Implemented |
| `sin` | Implemented |
| `sinh` | Implemented |
| `sqrt` | Implemented |
| `sumprod` | Implemented |
| `tan` | Implemented |
| `tanh` | Implemented |
| `tau` | Implemented |
| `trunc` | Implemented |
| `ulp` | Implemented |

## re

`re.findall(pattern, string, *, flags=0)` accepts a literal text pattern
and a typed string, returning a list of matched strings. Supported patterns
compose literal characters, dot, positive or negated character classes, and
greedy repetitions of individual character predicates. The flags keyword
accepts literal integer combinations of ASCII, DOTALL and UNICODE. Global
inline flags include `(?a)` and `(?s)`. Use the Unicode string profile for
non-ASCII character categories. ASCII regex flags always use ASCII categories.

Compiled and dynamic patterns, bytes, capturing groups, general alternation,
anchors, lookarounds, lazy repetitions and other flags have positioned
conversion boundaries.

## statistics

`statistics.median_low()` sorts a supported iterable and returns the original
selected value. On empty input it raises `statistics.StatisticsError`, which
is caught by `except ValueError`. The exception class is not yet exposed as
an importable object.

## heapq

| API | Status |
|---|---|
| `heapify` | Implemented |
| `heapify_max` | Implemented |
| `heappop` | Implemented |
| `heappop_max` | Implemented |
| `heappush` | Implemented |
| `heappush_max` | Implemented |
| `heappushpop` | Implemented |
| `heappushpop_max` | Implemented |
| `heapreplace` | Implemented |
| `heapreplace_max` | Implemented |
| `merge` | Implemented |
| `nlargest` | Implemented |
| `nsmallest` | Implemented |

The core min/max heap operations support mixed integer and float items in
all integer modes, including exact BigInt comparisons without binary64 rounding.

Fixed and runtime-length tuple keys preserve their original layouts and
compare corresponding fields and length lexicographically. Framed builtin
mismatches raise when the incompatible field is reached.

Fixed tuple heap keys may contain shared lists of source objects.
Lexicographic comparison observes in-place changes made by element callbacks
and honors Python identity shortcuts before comparing list elements.

Core heap operations select typed shared storage for proved list keys. They
use lexicographic comparison and preserve the key object when returned.

List heap keys may contain floats, retaining element identity for NaN
shortcuts and Python lexicographic ordering.

Core `heapq.merge()` lazily merges retainable typed sources with sealed
ordered items. It preserves stable ties, original cursor consumption and
`reverse=True`. Callable keys and unproved source iterator construction
remain positioned diagnostics.

## bisect

| API | Status |
|---|---|
| `bisect` | Implemented |
| `bisect_left` | Implemented |
| `bisect_right` | Implemented |
| `insort` | Implemented |
| `insort_left` | Implemented |
| `insort_right` | Implemented |

## itertools

Direct typed frames currently adapt canonical `repeat`, `chain`, `islice`,
`pairwise`, `accumulate`, `product`, `combinations`, `permutations`, and
`combinations_with_replacement`, including saved aliases, lazy consumption, shared mutable values,
loop/comprehension consumers and their builtin class-info queries. `chain`
defers acquisition of each input iterator until it is reached; `chain.from_iterable`
and the other entries in the retained inventory below still need direct adapters.

| API | Status |
|---|---|
| `accumulate` | Implemented |
| `batched` | Implemented |
| `chain` | Implemented |
| `combinations` | Implemented |
| `combinations_with_replacement` | Implemented |
| `compress` | Native lazy data and selector cursors |
| `count` | Implemented |
| `cycle` | Implemented |
| `dropwhile` | Lazy native cursor for a typed predicate and source |
| `filterfalse` | Implemented |
| `groupby` | Shared group cursors, identity-first key equality, and source `__eq__` and truth callbacks |
| `islice` | Implemented |
| `pairwise` | Implemented |
| `permutations` | Implemented |
| `product` | Implemented |
| `repeat` | Shared cursor, str/repr, direct `__length_hint__()` |
| `starmap` | Typed callbacks with tuple, list, range, str and bytes argument rows |
| `takewhile` | Lazy native cursor for a typed predicate and source |
| `tee` | Implemented |
| `zip_longest` | Implemented |

## functools

Canonical `reduce` calls have direct native folds with captured callbacks,
positional/keyword `initial`, empty/single input behavior, mutable accumulator
identity, shared iterator sources, and direct eager generator sinks. Missing
initial values remain distinct from an explicit `None`. Callback errors and
source exhaustion retain their separate Python meanings. Other entries below
remain the retained runtime inventory unless documented on the direct path.

| API | Status |
|---|---|
| `Placeholder` | Implemented |
| `WRAPPER_ASSIGNMENTS` | Implemented |
| `WRAPPER_UPDATES` | Implemented |
| `cache` | Implemented |
| `cached_property` | Native for source-method decorators with per-instance caching, assignment and deletion |
| `cmp_to_key` | Implemented |
| `lru_cache` | Native for constant integer or `None` maxsize, default 128, and `typed=False` |
| `partial` | Typed callable with immutable captured arguments and keyword overrides |
| `partialmethod` | Typed instance binding for plain source functions and retained immutable arguments |
| `reduce` | Implemented |
| `singledispatch` | Implemented |
| `singledispatchmethod` | Implemented |
| `total_ordering` | Native comparison operators for a sole decorator on an ordinary source class without inheritance, with boolean or `NotImplemented` root results |
| `update_wrapper` | Implemented |
| `wraps` | Default metadata for typed source functions used as module-level decorators |

`functools.singledispatch` and `singledispatchmethod` support class and union-type registrations.
Integration with ABCs from unsupported modules is limited.
The special functions in `math` do not always match CPython's `libm` results bit for bit.

Dictionary item assignment and `set.add` raise a catchable `TypeError` for
builtin list keys and elements.

`types.MappingProxyType` and dictionary views' `.mapping` expose live,
read-only views of typed `dict`, `defaultdict`, and `Counter` objects.
Lookup, membership, iteration, copying, and derived dictionary views use
the same backing mapping. Indexed writes and deletions raise `TypeError`.

`bytearray.replace` accepts bytes, bytearray and supported array buffers and
returns an independent bytearray.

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

The bundled key-free `sortedcontainers.SortedList` supports `+`, `*`,
their reflected forms, the in-place forms `+=` and `*=`, and subscript
slice reads and deletion with integer or omitted bounds.

Source item methods receive typed `slice` objects for subscript slice
syntax. `slice.indices(length)` accepts integral lengths and normalizes
bounds in the selected integer mode.

The entry script sees `__spec__ is None`. Linked source modules expose
their own import spec identity and truth value through the name, a module
attribute, or a direct import.

An ordinary module `__name__` assignment updates the current namespace,
including assignments made by functions with a `global __name__` declaration.

Plain module-scope source functions expose `__defaults__` and
`__kwdefaults__`. Positional defaults can be replaced with the same number
of entries. A typed keyword-default dictionary retains its identity and
supports indexed updates used by later calls.

Leaving an exception handler clears its module or function target binding.
A later lookup can raise and catch the corresponding name error.

Linked source modules without relative imports support ordinary
`__package__` writes through a global binding or through the module object.

A retained source generator can accept, retain, or yield linked source
module objects with their original namespace and identity.

A generator expression created in a class body evaluates its first iterable
in that class scope and resolves later lexical reads when it resumes.

`itertools.accumulate` can use an explicit initial value with a different
type from the items when the callback accepts both types.

The `operator.getitem`, `operator.setitem`, and `operator.delitem` functions
use the native subscription protocols for supported containers and source
classes. Stored slices can be read from supported sequence layouts or
passed to a source item method.

`operator.itemgetter` retains typed runtime keys for builtin sequences and
plain dictionaries, including negative indices and text keys.

Zero-argument `super().name` reads sealed base properties and creates
bound source methods in single-inheritance instance methods and property
accessors. A saved bound method retains its original receiver.

Plain classes with an inert body can be defined inside ordinary functions.
Each execution creates a fresh class with its own identity.

An ordinary list or dict can refer directly to itself when the compiler
proves a single allocation and self-only elements or values. Aliases,
indexed reads and writes, length, and identity use the original container.
`print`, `str`, and `repr` display a self-only list with the usual `[...]`
placeholder for each recursive entry.

Ordinary `def` statements inside module-scope loops publish a fresh
function on each execution, with defaults captured at that execution.

Source star imports accept an `__all__` sequence computed by a closed
source helper when its arguments, local values, and branch outcomes are known.

Ordinary module-level classes can inherit from multiple statically linked
classes in the same module. Typed member lookup and `__mro__` follow C3
order, and `__bases__` preserves the direct bases in declaration order.

`isinstance(value, dict)` and `issubclass(type, dict)` recognize the
bundled `sortedcontainers.SortedDict` ancestry. The bundled class keeps its
native sorted storage and its own dictionary API.

An instance can shadow an ordinary `staticmethod` or `classmethod`
without replacing the class member.

## collections

| Type or factory | Public APIs |
|---|---|
| `deque` | append, appendleft, clear, copy, count, extend, extendleft, index, insert, pop, popleft, remove, reverse, rotate, maxlen |
| `defaultdict` | Dictionary operations, `default_factory`, `copy`, `fromkeys` |
| `Counter` | Dictionary operations, `elements`, `most_common`, `subtract`, `total`, `update`, integral arithmetic, set operations, comparisons |
| `namedtuple` | defaults/module/rename, _fields, _field_defaults, _make, _asdict, _replace, __match_args__ |
| `OrderedDict` | Dictionary operations, `move_to_end`, `popitem(last=...)`, order-sensitive comparisons between OrderedDict instances |
| `ChainMap` | Constructor with builtin dict or OrderedDict layers, subscript lookup, positional `get`, truth testing, `isinstance` |
| `UserDict` | Native constructor, indexed reads and writes, positional `get`, `clear`, shared `.data`, length, truth, display and `isinstance` |
| `UserList` | Native constructor, integer indexing and assignment, `append`, `insert`, `pop`, `reverse`, `clear`, shared `.data`, length, truth, display and `isinstance` |
| `UserString` | Native constructor, integer indexing returning another wrapper, string conversion, representation, `.data`, length, truth and `isinstance` |

`Counter` stores integer, boolean and float counts in the same typed mapping.
Construction, mutation, `most_common` and `total` support finite fractional
counts. `elements` rejects float counts when iteration reaches them. Counter
arithmetic, set operations, and comparisons currently require integral counts.

`Counter.fromkeys` raises `NotImplementedError`, as it does in CPython.
`Counter.update` can be retained as a bound method and called with a typed
iterable, mapping, or explicit keywords.
`Counter()` and `defaultdict()` report excess positional arguments as
catchable `TypeError`. `defaultdict()` checks the factory first.
The native user containers support the operations listed above. Slicing, iteration,
subclassing and rebinding their `.data` attribute require separate support.

Canonical `sum` accepts positional or keyword `start` through direct calls,
captured aliases and source-function arguments. Signature errors preserve the
evaluation of every explicit argument, including eager generator construction,
and do not consume a rejected iterable. This binding uses the same supported
numeric and iteration protocols as positional calls.

## sys

Native `sys.exit(status=None)` and site-provided `exit(code=None)` / `quit(code=None)`
support direct calls, captured aliases and source-function arguments. Termination
unwinds native frames and context managers before returning the process status.
Suppression by `__exit__` resumes execution. Site exit helpers close the shared
standard input; `sys.exit` leaves it open. Builtin scalar and container payloads
retain their shared values until final display. Source instances with supported
display methods are rendered after cleanup at uncaught exit. A suppressed exit
does not call the display method.
Integer statuses use Python's signed-64 conversion before platform status truncation;
values outside that range produce status 255 on POSIX. Source arithmetic still
uses the selected i64, i128 or BigInt policy.

| API | Status |
|---|---|
| `stdin`, `stdout`, `stderr` | Mutable standard streams; text/binary-buffer I/O, `fileno`, `isatty`, text `encoding`/`errors` |
| `argv` | Lazy shared typed list of actual OS arguments, including invocation argv0; also available through canonical `getattr(sys, "argv")`; valid Unicode in either string mode, with an explicit surrogateescape representation boundary |
| `exit` | Raises `SystemExit` |
| `setrecursionlimit`, `getrecursionlimit` | Set and retrieve the recursion limit |
| `set_int_max_str_digits`, `get_int_max_str_digits` | Direct typed-frame digit-limit state; bounded conversion/display support described above |
| `exception`, `exc_info` | The active exception, including `except*` subgroups, inheritance across function calls, and generator suspension/resumption |

Unlisted `sys` APIs are unsupported.

## Additional modules

Fixed-name imports resolve supported builtin and enabled frozen module
identities, such as frozen `os`, before searching local module paths.

| Module | Supported features |
|---|---|
| `__future__` | All known features, `compiler_flag`, release metadata, validation of future-statement placement, inheritance in `compile`/`eval`/`exec` |
| `types.GenericAlias` | Native runtime values from builtin subscriptions with closed class arguments, such as `list[int]` and `tuple[int, ...]`. Supports origin, arguments, empty parameters, names, representation, equality and identity. Parameterized classinfo raises when reached in `isinstance` or `issubclass`. Calls, hashing, MRO integration and parameter substitution remain runtime-inventory APIs. |
| `types.UnionType` | The same type as `typing.Union` in Python 3.14 |
| `string.templatelib` | Template literals with typed `strings`, `values`, `interpolations` and interpolation metadata. Module constructors and `convert` are runtime-inventory APIs. |
| `typing` | `TypeVar`, `ParamSpec`, `TypeVarTuple`, `TypeAliasType`, `Generic`, `Unpack`, `Union`, `ForwardRef`, `NoDefault`, `ParamSpecArgs`/`ParamSpecKwargs`, `get_args`/`get_origin`; the whole module is not supported |
| `time` | Clock readings, `sleep`, `get_clock_info(name).monotonic` and `.adjustable`, and read-only UTC `gmtime([seconds])` fields including `tm_zone` and `tm_gmtoff` |
| `fnmatch` | `fnmatch` and `fnmatchcase` on `str` names and patterns, with CPython's `*`, `?`, `[seq]` and `[!seq]` translation (POSIX `normcase` is the identity); bytes patterns and `filter`/`translate` remain unsupported |
| `collections.abc` | Class names imported for (lazily evaluated) annotations, such as `Callable` and `Iterable`; runtime use of the classes is not supported |

`sorted` and `list.sort` accept source `__bool__` and `__len__` for
`reverse`. `sorted` consumes the iterable first. `list.sort` checks the
flag before detaching the live list. Both check it before extracting keys.

Typed frame sorting supports `sorted(iterable, *, key=None, reverse=False)` and exact builtin `list.sort(*, key=None, reverse=False)` with captured source functions, closures, lambdas, builtin adapters and bound source methods as keys. Keys run once per input element before ordering; reverse sorting remains stable. Integer/boolean, text/bytes, and finite tuple/list key shapes use native comparisons while retaining element references. Direct source ordering objects use registered rich comparisons and the fallible stable Powersort kernel, including reflected methods, actual homogeneous-class `NotImplemented` retry order, callback effects and in-place mutation errors. Floating NaN ordering and nested container keys with custom rich comparisons remain unfinished.

Canonical `sorted` and captured aliases consume nonescaping generator expressions
directly into their final sorting buffer. The outer iterator is captured before
later arguments, all elements are collected before key callbacks, and element
references remain shared. Generator-body stopping uses PEP 479; key callback
exceptions propagate from the collector.
Canonical standard-stream aliases can be retained in lexical cells; their
distinct static identities need no runtime payload, while cell presence still
tracks initialization. Rebinding a captured reader to a different standard
stream operation remains an explicit callable-protocol diagnostic.

`Counter -=` applies integral counts from Counters or builtin dictionaries
to the original object before deleting nonpositive entries. Key order
and existing aliases follow Python semantics.

Canonical eager native-member capabilities also admit original generator
expressions to `Counter` construction and its sealed `update`/`subtract` methods.
The shared generator collector writes directly into count storage; it preserves
argument order, body frames, PEP 479 and dictionary mutation checks without an
intermediate list. Saved generators, lazy adapters and arbitrary user methods
still require general suspension state.

`itertools.product` captures its input pools at construction and emits results
from concrete pool/index state. Runtime `repeat`, zero dimensions, mutable
element aliases and eager generator inputs are supported. Small proved ranks
retain Rust tuple field types; other ranks use typed immutable tuple storage.
Keyword argument-count errors take precedence over keyword-name and
`repeat` validation after argument evaluation.
Source generators can retain a typed product cursor and its owned pools
across yields.
Native `graphlib.TopologicalSorter(graph).static_order()` handles typed
dictionary graphs with list or tuple predecessor sequences, in insertion
order. The lazy cursor detects cycles when advanced. Incremental graph
operations and direct `CycleError` imports remain positioned diagnostics.

Native `itertools.tee` provides independent lazy branches of a typed
iterator. Each branch advances on demand. Splitting an existing branch
copies its position, and the lag buffer retains values still needed by a
live branch. Custom source iteration and count conversion remain
positioned diagnostics.

`itertools.batched()` returns lazy typed tuples of the requested runtime
builtin integral size, using the original input cursor. In strict mode,
an incomplete final batch raises and permanently exhausts the cursor.

General stored generators still require suspension state.

`combinations`, `permutations`, and `combinations_with_replacement` also capture
one immutable input pool at construction and emit tuples lazily from native
indices/cycles. They support positional/keyword arguments, dynamic `r`, the
permutation default/None rank, mutable item identity, source errors, shared
partial consumption, generator pools, and runtime-rank tuple unpacking. Rank
conversion and pool consumption retain each API's Python ordering.
Keyword-only calls over the supported constructor arity use CPython
keyword count errors after evaluating their argument expressions.
Expanded `product(*pools)` accepts typed iterable argument packs and checks the
runtime rank. Fixed tuple packs retain heterogeneous positions. A fixed tuple
pack can pass an explicit key to `groupby`. Runtime-arity groupby packs still
need their own binding adapter.

The `itertools.groupby` constructor checks excessive arguments and its
required iterable before validating unknown keyword names.
The eager-member capability registry also recognizes admitted keyword iterable
arguments; unrelated user/lazy calls do not gain eager generator admission.

Typed frame `enumerate` values now have shared concrete cursor state, including
source aliases, keyword starts, returned iterators, generic `zip`/sorting/extrema
consumers and class-info queries. Source pulls precede index advancement, so
reentrant pulls and transient source exhaustion retain Python ordering. Index
values use the selected integer policy; stored generator sources still require
general suspension state. Existing ordinary immediate for/comprehension forms
retain their direct lowering.

### Shared reverse iteration

`reversed()` uses registered native cursors for shared deques, lists, fixed tuples,
variadic tuples, strings, bytes, and ranges. Cursors share their position through
aliases. List cursors retain their original endpoint and observe replacement and
shrink operations; exhausted cursors stay exhausted. Unicode mode walks backward
by codepoint, while ASCII mode uses byte positions. Range reversal computes the
last element directly without materializing values or requiring a machine-sized
length. Fixed-width endpoint calculations preserve the selected integer policy.

Shared `deque.rotate()` and `deque.reverse()` keep object identity. Rotation of a
deque with at least two elements invalidates live cursors, including a rotation
by zero. Reversal changes the values seen by existing cursors without invalidating
them. A reverse deque cursor checks mutations while active and stays exhausted
after its last item, matching Python's distinct forward/reverse cursor rules.
Custom sequence fallback methods and user `__index__` adapters
remain explicit conversion boundaries.


Canonical `operator` callables `add`, `sub`, `mul`, `and_`, `or_`, `xor`, `lshift`,
`rshift`, `floordiv`, `mod`, and `truediv` share the corresponding typed binary
operation planners. Captured aliases work as fold callbacks. Canonical
`operator.matmul` and `operator.imatmul` share the source matrix slots used by
`@` and `@=`, including reflected dispatch and `NotImplemented` fallback.
Canonical `operator.itemgetter` checks builtin sequence indexes against the
host index width. Multiple lookups run from left to right, including when
a later index cannot fit.
Integer keys also support native ranges and typed dictionaries, including
BigInt keys and range positions wider than the host index size.

Canonical `operator.attrgetter` accepts literal member names, including multiple
and dotted names, over ordinary source fields and methods. `operator.methodcaller`
binds source methods with immutable captured positional and keyword arguments.
The resulting callables work as typed keys. Dynamic selector names, custom
descriptors, and mutable captured arguments remain positioned diagnostics.
Integral BigInt true division uses exact rational rounding
to binary64; other missing floating interoperations retain diagnostics.

BigInt numeric expressions support direct binary64 addition, subtraction,
multiplication, true/floor division and remainder when a float operand is
present. Integral operands convert once through the exact `Int.ratio` helper,
with overflow errors instead of silent infinity. Pure integral true division
retains its existing exact-ratio path.

Builtin scalar integer/binary64 comparisons (`==`, `!=`, `<`, `<=`, `>`, `>=`)
are exact in every integer mode, including BigInt and finite numeric alternatives.
They preserve signed zero, infinities, NaN, operand order, and comparison-chain
short-circuiting. BigInt comparisons inspect existing limbs and float bits without
converting the integer to binary64 or allocating an intermediate integer.
Identity-sensitive floating container comparisons remain separate requirements.

Canonical `math.isnan`, `isinf` and `isfinite` have direct native boolean
adapters for builtin integers, booleans and floats, including closed unions.
They check BigInt conversion overflow and observe identity-aware float values
without creating new float objects. Custom numeric conversion methods remain
explicit diagnostics.

Canonical `math.sqrt`, `floor`, `ceil` and `trunc` have direct numeric adapters
for int/bool/float values and captured aliases. Integer rounding retains exact
integers; square root converts integers once to binary64 with overflow checks.
NaN, infinities, signed zero and positioned argument errors follow Python 3.14.
User numeric conversion protocols remain explicit unsupported diagnostics.


Canonical `math.log`, `log2` and `log10` support builtin real arguments,
including huge positive BigInt values without converting them to infinity.
`log` accepts an optional positional base. Domain errors distinguish integral
and floating inputs; argument capture and base conversion retain Python order.

Canonical `typing` annotation aliases may be imported without using annotations
for inference. Their initialized binding presence is retained; runtime alias
object operations remain positioned diagnostics. Linked compiler-feature
exports retain the same unobserved-symbol behavior. `typing.cast` evaluates
its arguments normally and returns the original value, without conversion or
copying mutable payloads. Import binding presence is updated after each actual
linked import, including `globals()` membership observations.
The standard `typing.TYPE_CHECKING` export is a boolean initialized to
`False`. Direct imports and module attribute reads share the ordinary module
binding rules.

Canonical `typing.NewType(name, supertype)` creates a distinct callable
marker. A marker returns the original argument, retaining shared mutable
values. Reads of its name, qualified name, module and supertype are supported.
Integer identity observations use proved input provenance.
Identity comparisons for text and bytes preserve proved aliases. Independent
canonical `input()` or default UTF-8 encoding results follow CPython's
empty and single-character or single-byte sharing rules where applicable.

Unobserved type metadata passed to the captured canonical `typing.cast` `typ`
parameter supports nested subscriptions of canonical `typing` aliases and
builtin generic classes. Builtin type objects, ordinary source class objects,
fixed type-parameter tuples, closed literal parameters and callable parameter
lists use dedicated compiler-symbol carriers. Assignments, source-function
argument/return transport and aliases retain their actual evaluation order;
conditional expressions evaluate only the selected metadata branch.
`cast` returns its `val` without deriving or changing its type from `typ`.
Constructor arity, type-argument validation and closed forward-reference syntax
errors follow the host Python 3.14 `typing` implementation after evaluating the
original receiver and index expressions. No source expression is executed by
the converter. Dynamic scalar parameters, arbitrary mutable parameter packs,
custom metadata hashing/equality, metadata warnings, and general observation
of metadata objects remain positioned diagnostics. Printing, truth tests,
comparison, exposed metadata attributes and calling these compiler symbols do
not silently produce Python `None` or runtime metadata objects.

`dataclasses.dataclass` supports a single `@dataclass` (or `@dataclass()`)
decorator on a top-level class without bases. Fields are annotated class-body
names in declaration order with no default, an immutable constant default,
`field(default=constant)` or `field(default_factory=list)`; methods and
properties are kept. The generated `__init__` binds positional and keyword
fields with Python binding errors, `==`/`!=` compare the fields of two instances
of the same class (also in `list.index`, `count`, `remove` and `in` over
lists), and `repr`/`str`/`print` show `Name(field=value, ...)`. Decorator
options beyond the admitted defaults and `frozen`, `ClassVar`/`InitVar`/`KW_ONLY`,
inheritance, user special methods, container equality, field deletion and
self-reaching field types remain positioned diagnostics. Assigning a mutable
dataclass instance as a dictionary key raises `TypeError` at execution time.
Hashing frozen dataclasses is a positioned diagnostic.

`typing.NamedTuple` supports canonical class syntax, including nested source
classes and captured factory aliases. Constructors support positional and
keyword fields, shared trailing defaults and Python binding errors. Records
retain their nominal type for `isinstance`, field reads, `_fields` and repr,
while equality, ordering, compatible native hash keys, unpacking and iteration
follow tuple behavior. Tuple conversion and constant fixed-layout slices return
plain tuples. Annotations do not request or perform runtime value coercion.
Reading a field shared by finite NamedTuple alternatives selects the declared
position for the actual record and retains shared mutable field storage.
An optional `None` receiver raises `AttributeError`.
The class exposes `_field_defaults` as an ordered, mutable dictionary whose
initial values share the constructor defaults.
Class field reads produce `_tuplegetter` descriptors. These can be saved and
used with explicit `__get__(instance[, owner])` calls, including with ordinary
tuples. Their documentation, representation and identity between field
descriptors are preserved.
Dynamic functional factory definitions, record identity, remaining source
method protocols, effectful annotation metadata, descriptor replacement,
runtime-length positional expansion and heterogeneous
named/plain tuple key storage remain explicit unsupported protocols.

Builtin `float()` supports zero/default construction, builtin int/bool/binary64,
text and bytes in every integer mode, including captured constructor aliases
and typed frames. BigInt integral conversion uses exact rational rounding and
raises `OverflowError` beyond binary64 range. ASCII mode parses numeric bytes
without Unicode digit tables; Unicode text mode also accepts Unicode decimal
digits and whitespace. Bytes retain ASCII-only numeric rules in either mode.
Invalid input preserves the original text/bytes repr in the error message.
Custom `__float__` and `__index__` protocols remain positioned diagnostics.

Direct `float.from_number(value)` and `complex.from_number(value)` accept
builtin numeric values and the typed source `__float__`/`__complex__` hooks.
They reject strings and byte buffers with `TypeError` without parsing them.

Linked native instances support `isinstance(value, source_class)` through their
captured class-definition references. Saved class/builtin aliases, finite class
arguments and nested classinfo tuples preserve short-circuit behavior, including
invalid later members. Matching uses actual class-object identity, including
same-named classes from different modules. Instances of single-inheritance
subclasses match their base classes through the static class hierarchy;
metaclass instance-check protocols still require their own registered adapters. This does
not implement finite class-constructor unions or new class-object admission.

Canonical `string.Template` supports builtin string patterns and typed
keyword values for `substitute` and `safe_substitute`. `string.Formatter.format`
uses the typed native path for literal root fields and format specifications.

Captured `functools.cmp_to_key` factories also produce typed wrappers with
readable `.obj` and rich comparisons. `min` and `max` accept the factory as
a key without allocating wrappers for the candidates. Pairwise heap selection
in `heapq.nsmallest` and `nlargest` also avoids per-item wrapper allocation.

Canonical `functools.cmp_to_key` factories are accepted as `sorted` and
`list.sort` keys. Captured comparators, aliases, closures and bound methods use
the normal typed callback ABI. Sorting is stable and follows Python 3.14's
less-than comparison sequence, including reverse order, non-total results,
callback side effects and failures. Sorting accepts builtin numeric results
and source objects with a native rich comparison against zero. Python truth
conversion consumes the comparison's result, including source truth callbacks.
Unorderable results retain Python's runtime error.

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

Native module-level function declarations admit typed source decorators.
The decorator expressions run before defaults and are applied inside
out. The resulting value becomes the function name. If application
raises, any older binding remains visible.

Module-level ordinary source classes also accept typed source decorators
that return the same native class layout. Decorator expressions execute before
the class body. Calls run from the innermost decorator outward before binding
the class name. Arbitrary replacement layouts remain positioned diagnostics.

Saved source bound methods expose `__name__` and the original receiver via
`__self__`. Bound methods with a captured class-slot function expose that
same callable through `__func__`, including inherited classmethods. Later
class-slot changes leave the saved callable intact. Finite method families
select the metadata of the actual receiver and function.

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

Source functions accept extra explicit keywords through `**kwargs`, including
keyword names that match positional-only parameters. Each call receives a fresh
dictionary in insertion order. Invalid source bindings raise a catchable
`TypeError` after argument evaluation.

Arbitrary decorator replacement, stacked descriptor composition, raw class-body
`classmethod` descriptor values, classmethod constructor overrides and mutable
method-slot replacement remain positioned conversion errors. Multiple
inheritance, metaclass and descriptor metadata support is not implied by this
subset.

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

Source context managers with ordinary `__enter__` and `__exit__` methods use
retained type-level method lookup and typed cleanup regions. Normal exits,
exceptions, `return`, `break` and `continue` run cleanup once; nested managers
unwind in reverse order. A truthy cleanup result suppresses body errors, and
cleanup errors preserve the preceding exception chain and original source
frames, including a body error raised inside an active outer handler. `as`
target binding occurs inside the protected region, after entry.

A truthy `__exit__` leaves a pending return or loop transfer intact.
Native flow includes a suppression continuation when the protected
region can raise and cleanup can suppress that exception.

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

Canonical `contextlib.nullcontext(enter_result=None)` and `contextlib.suppress(*exceptions)`
work as native `with` managers. `nullcontext` returns its original entry value.
`suppress` selects supported exception classes, subclasses and nested tuples
of classes, preserving unsuppressed errors and pending control flow.

The richer error context layout and rendering helpers are selected only for a
reached native `with` region. Programs without such a region retain their
ordinary error layout and generated source bytes.

Extended assignment targets support `first, *rest, last = source`, including
heterogeneous tuples, shared lazy iterators and nested targets. The remainder
is a fresh typed list retaining element handles. Each unpack level finishes
iteration and checks arity before storing any of its targets. Scalar/default
noniterable inputs retain the runtime unpacking TypeError, and map/zip callback
errors retain their original source frames. Custom iterator protocols remain
explicit unsupported diagnostics.

Retained generator expressions allocated once at module scope can reject
reentrant `next()` through a statically bounded callback cycle. They raise
CPython's `ValueError` at the reentrant call and keep the outer cursor running
when its callback handles the exception.

Native source generator frames can define and call a local function. The
definition runs when execution reaches it, and calls share lexical cells
across suspension. Retaining arbitrary escaping callables still needs
a proved frame lifetime.

Statement-yield source generators support direct `send(None)`, `close()`,
and injection of a supported exception instance with `throw()`.
Statement `yield from` over an ordinary list retains the live list cursor.
`print` and `repr` display the source generator’s qualified name and cursor
identity, including when a body return makes all yields unreachable.
Explicit raises run through the typed exception path. A non-nested `try/finally`
with a nonsuspending cleanup keeps the pending cleanup across yields, including
when a reached `close()` or `throw()` resumes the frame.

Source generators retain shared `bytearray` and `array.array` storage across
suspension. Indexing and retained forward or reverse buffer iterators see
mutations to the original object.

Independent construction sites for an eligible plain source class can each use
typed instance fields and method bodies. This supports distinct callback and
element types in multiple ACL SegTree instances. The proof requires constructed
bindings in the entry module or a function, with uses limited to instance
attributes and immediate method calls. Code that observes class or method
identity keeps the canonical class layout.

Source generators can return or keep generator-expression cursors across
suspension, with shared lexical cells and multiple clauses. The registered
ownership graph must cover all retained fields and remain acyclic.
A source instance can be retained alongside independent cyclic classes if the
retained instance cannot reach those classes through its owned fields.

Assignment expressions in retained generator expressions with several
`for` clauses update the enclosing module binding or closure cell at pull
time, including in filters that discard an item.

Canonical `isinstance` guards refine finite local and module-body alternatives
for builtin types and plain source-class identities. Saved canonical predicates/types and
literal tuples of type names are supported; same-spelling user functions do
not receive builtin assumptions. Guard argument/callee evaluation remains in
source order. Analysis waits for unresolved producers before entering guarded
arms, and unreachable arms do not contribute false call/return/storage types.
Read-only captured bindings retain point types in their owning function while
their closure storage keeps the complete shared ABI. Descendant rebinding,
arbitrary classinfo expressions and externally visible module cells retain
conservative facts. List methods selected after narrowing retain alias identity.
Identity comparisons with `None` also refine private module-body slots when
analysis proves that the binding has no external writers.
Loop joins still retain a possible zero-trip entry, so some post-loop operations
remain explicit capability diagnostics. Builtin `bytes` is also available as a
type-predicate object; its constructor protocol is a separate capability.

The same extended target planner is used in ordinary `for` loops, list/set/
dictionary comprehensions and consumed generator expressions. Comprehension
name targets retain their lexical scope. Indexed and attribute targets in
comprehensions and retained generator expressions use ordinary assignment to
the selected object, preserving evaluation order and visible mutations.

Repeated execution of a nested `def` now creates a distinct native function
identity with its own captured default values. Saved aliases and returned
functions retain that instance's defaults, including mutable defaults and
keyword-only parameters, while body free variables keep their shared lexical
cells. A default-expression failure leaves the previous successful binding
intact. Default payload ownership participates in cycle checks. Distinct
nested definitions of one name publish the active function after evaluating
its defaults. Saved aliases still refer to their original definition. Ordinary
writes and deletes of the same lexical name remain separate capabilities.

Stable sibling functions can be lexical defaults. Their name lookup runs at
definition time, and the captured callable retains its original enclosing
invocation when used or returned.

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
prerequisite for source numeric/reflected operator dispatch; it does not by
itself enable user-defined numeric special methods. Programs without singleton
values omit its runtime declaration.


Native frame `for` and `while` loops support exhaustion `else` suites. Normal
exhaustion and `continue` enter the suite; a completed `break`, `return`, or an
unsuppressed exception skips it. Break edges join after the suite, preserving
zero-trip bindings and values assigned only by the suite. Inner loop suites
can transfer to the enclosing loop. Context-manager cleanup runs before a
pending transfer takes effect, including suppression of an error that replaced
a pending break. Literal true/false while conditions omit unreachable suites
without resolving their contents. These loops compile to typed Rust control
flow, without a bytecode interpreter or generic execution loop.

Plain source-class cycles with scalar/`None`/direct-instance fields, fixed tuples
recursively containing these values (including sealed native NamedTuple records),
and their finite alternatives have a native trial-deletion collector. Weak registration,
external alias counts and physical-edge tracing preserve live identities, including
repeated handles inside tuples; borrowed
objects are conservative roots. Collection clears unreachable field storage
without source callbacks. Programs with acyclic class ownership types do not
include the collector.
Shared homogeneous tuple carriers, mutable-container/callable/closure-mediated
cycles, `__del__`, weak-reference protocols
and resurrection remain unsupported. This does not implement general arena or
container collection.


Comparing a list and a tuple for order raises a catchable `TypeError`.
Lexicographic comparison raises only when it reaches an incompatible pair.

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

Source generators preserve a terminal `return` value with supported native
payload types in the first `StopIteration`. An exception handler can inspect
its `value` and `args`. Returning `None` and later pulls produce an empty
`StopIteration`. Iteration and `next(cursor, default)` consume completion
without the terminal value.

Generator body `StopIteration` becomes `RuntimeError` with its complete
original direct-cause traceback. Canonical builtin exception classes and
stored exception instances use the shared typed exception protocol. No type
error or unsupported operation is hidden by a runtime interpreter fallback.

Canonical `KeyError` displays a single argument with `repr`. Native `OSError`
and its builtin subclasses retain typed constructor metadata and select the
Linux errno subtype. `UnicodeDecodeError` accepts builtin bytes and retains
the codec name, input, positions and reason.

Native `ExceptionGroup` accepts a string and a list or tuple of native
exceptions. Starred exception clauses split nested groups by exception type
and execute in source order. Bare reraises and unhandled children retain
their original hierarchy. Group metadata and representation need separate
adapters.

Caught exception bindings support `args` and `__suppress_context__` reads
inside the handler. Explicitly constructed exceptions retain their typed
argument tuple and references to mutable arguments. Ordinary message-only
native errors expose their message argument. Specialized synthesized errors
that need unavailable typed inputs report the missing metadata at the read.
An explicit `raise ... from ...` sets the suppression flag, including
`from None`; an implicit context leaves the flag clear.
Source exception initializers support ordinary positional and keyword binding
with literal defaults. Constructed and caught exceptions share the typed
fields set by the initializer, including aliases to builtin containers.
Their `args` remains the original positional argument tuple.


Captured source class references can be used by typed eager/lazy consumers,
including map callbacks. Their real __init__ signatures bind the already
captured positional, keyword and default values. Allocation retains the
captured class object and defining module; aliases and finite class/function
alternatives dispatch to the appropriate concrete constructor. Zero-length
sources never call the initializer. Invalid bindings raise Python TypeError
when the callable is actually invoked. Source constructors validate the
initializer result after its side effects and raise `TypeError` for a non-None
result. An explicit `__init__` method call returns the original value.
Captured nominal NamedTuple class references use their original typed field
signature, including in map callbacks. Source classes and NamedTuple class
constructors accept fixed tuple operands expanded by `*`.

An ordinary source `__new__` or its explicit `@staticmethod` form receives
the actual class in direct and captured constructor calls, including typed
callbacks. When the result is outside the requested class hierarchy, the
original return value passes through and the initializer is skipped.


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

Builtin list traversal retains the original object while observing later
append/extend, element stores/deletion, clear, reversal and sorting. Alias,
source-binding replacement, nested loops and comprehension effects use the
same solved allocation facts. Lists requiring live mutation use typed shared
handles; read-only lists keep ordinary owned-vector loops. Canonical iterator
adapters retain source allocation provenance without wrapping values in a VM.
Ordinary lexical value bindings support `del`, including conditional and
loop-carried unbound states. Imported/callable static-reference bindings still
need their own unbinding representation.

Owned typed vectors support indexed augmented assignment through the shared
stable-owner sequence capability. The receiver and index are captured before
reading the old element; the right-hand side runs before the final checked
store. Negative indices are normalized again after right-hand-side mutation.
Unaliased homogeneous arrays retain ordinary `Vec<T>` storage. Aliased builtin
lists containing floats or immutable float tuple fields use shared native list
handles without requiring an element-comparison protocol merely to store them.
Both native paths support fixed tuple identity where the original bindings
prove an alias or distinct literal allocation. They keep the same Rust tuple
layout and preserve both operand evaluations.

Float tuple construction and display retain Python formatting; identity-sensitive
floating element equality, membership and ordering remain explicit missing
protocols rather than silently using Rust's value comparisons.

An indexed update reuses its checked offset when shared semantic effect facts
prove that the right-hand side contains only closed builtin value operations
and reads. Potential callbacks, binding writes and mutations retain a separate
checked store, including negative-index normalization after a resize.
BigInt list indices are checked against the structural length directly, without
constructing a BigInt length or running arbitrary-precision addition/comparison.
Values outside signed i128 cannot index an in-memory Rust sequence.

Arbitrary-precision integer add/subtract/multiply/negate and ordering have
inlined checked operations for canonical signed-i128 values. Results that exceed
that interval retain exact limb arithmetic. Comparing a wide value with a small
value uses the canonical representation bounds, without allocating a temporary
small magnitude. Fixed-width modes retain explicit wrapping at every operation.

Fresh, nonescaping numeric matrix rows can use owned nested vectors, including
row literals and per-iteration repeated rows such as `[[False] * w for _ in
range(h)]`. Direct cell reads, assignments and augmented assignments share the
stable sequence-storage capability. Repeated outer rows, escaped row aliases,
shallow copies, reentrant operations and mutations observed by a row iterator
retain identity-preserving storage. Assignment and augmented assignment keep
their separate Python operand and error order.

Unpacking consumes proved fixed tuple fields directly even when normalization
classifies the producer as a method or another iterable-producing operation.
The source expression runs once, arity is checked before binding, and the
captured tuple's owned fields are moved into the targets without constructing
an intermediate integer vector.
Builtin `dict.popitem()` removes the last inserted live slot without scanning
other entries, retains the original key representation, and raises `KeyError`
on an empty dictionary. Reinserted keys use their new insertion position.

Canonical direct constructors and constructor callbacks consumed by `map` have
separate source call and heap-effect certificates. Registered numeric in-place
methods propagate their real source writes instead of invalidating every
independent namespace fact. List slices register fresh outer allocations while
preserving references to their elements. These facts can transport a proved
context value through a native numeric loop; constructors and operators that
modify that context still invalidate it.

Plain classes with mutable instance fields can retain fixed original method
bindings and shared metadata from their proved single class publication.
Mutable objects keep their shared identity and field updates. Replaced methods,
observable metadata, ambiguous publication and unproved callbacks retain the
corresponding checked native operations.

Native `typing.TypeVar` construction supports closed arguments at proved
single-execution module sites, including constructor errors and distinct
same-name type-variable identities in unobserved metadata. Repeated factories,
retriable initializer imports, expanded/implicit factory calls, and runtime
metadata-object observation retain explicit diagnostics. This native slice does
not establish the broader historical typing/runtime API claims above.

Literal `str.format` templates lower through Python's official field parser to
direct typed Rust string construction. Positional, named and automatic root
fields, escaped braces, `!s`/`!r`/`!a`, nested specifications, and constant
indexes on fixed tuples preserve eager arguments and field order. Runtime
`str.format` templates support positional and named builtin scalar operands,
including nested specifications. Attribute traversal, runtime subscript
traversal, expanded argument calls and nonliteral `str.format_map` remain
unsupported.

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

Native `decimal.Decimal` accepts text and builtin integers and supports
addition, subtraction, multiplication and comparisons with Decimal or
integer operands. Arithmetic uses the default 28-digit half-even context
and retains scale and signed zero. Other decimal arithmetic, custom
contexts, and direct decimal exception-class imports remain diagnostics.
