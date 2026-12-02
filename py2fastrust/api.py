"""Public Python API, independent of command-line filesystem writes."""

from dataclasses import dataclass, replace
from pathlib import Path

from .frontend import build_program
from .diagnostics import CompilationError, Diagnostic
from .source_locations import SourceLocation
from .native import try_generate_native
from .provenance import add_header
from .settings import apply_source_options, license_name, source_directives


@dataclass(frozen=True)
class TranspileOptions:
    integer: str = "i64"
    filename: str = "<input>"
    module_paths: tuple[Path, ...] = ()
    include_modules: tuple[str, ...] = ()
    optimize: bool = True
    license: str = "CC0-1.0"
    string_mode: str = "ascii"
    arithmetic: str = "rust"
    compact: bool = False


@dataclass(frozen=True)
class TranspileResult:
    rust_source: str | None
    diagnostics: tuple[Diagnostic, ...] = ()
    source_map: tuple[SourceLocation, ...] = ()
    backend: str = "native"

    @property
    def success(self):
        return self.rust_source is not None and not self.diagnostics


def transpile(source: str, options: TranspileOptions | None = None) -> TranspileResult:
    options = options or TranspileOptions()
    try:
        options = apply_source_options(options, source_directives(source, options.filename))
        if options.integer not in {"i64", "i128", "bigint"}:
            return TranspileResult(None, (Diagnostic("integer must be i64, i128, or bigint", options.filename, code="E004"),))
        from .native_arithmetic import MODES
        if options.arithmetic not in MODES:
            return TranspileResult(None, (Diagnostic("arithmetic must be rust or python", options.filename, code="E004"),))
        if options.string_mode not in ("ascii", "unicode"):
            return TranspileResult(None, (Diagnostic("string_mode must be ascii or unicode", options.filename, code="E004"),))
        if options.string_mode == "ascii" and _non_ascii_text_literal(source):
            # The ASCII profile assumes ASCII text; a non-ASCII str literal
            # proves otherwise, so the program needs the Unicode text model.
            options = replace(options, string_mode="unicode")
        try:
            options = replace(options, license=license_name(options.license))
        except ValueError as exc:
            return TranspileResult(None, (Diagnostic(str(exc), options.filename, code="E004"),))
        program = build_program(source, options.filename, options.module_paths, options.include_modules)
        from .native_module_linking import needs_linking,generate_linked
        linked=needs_linking(program,integer=options.integer)
        # Plain stdout.write statements are tried on the direct path first;
        # the linked path stays the general one for these programs.
        linked_fallback=linked and not needs_linking(program,integer=options.integer,scalar_stdout=True)
        if linked_fallback:linked=False
        if options.include_modules:
            return TranspileResult(None, (Diagnostic(
                "Cannot lower --include-module: prebundled runtime module lookup for compile/eval/exec is not implemented for the requested modules (" + ", ".join(options.include_modules) + "). Fixed-name source imports use static linking without this option.",
                options.filename, code="E006"),))
        from .native_wide_ints import sentinel_width
        # Constants beyond 64 bits that are only sentinels stay exact as
        # 128-bit native integers instead of the slower exact wide carrier.
        integer = sentinel_width(program, options.integer) or options.integer
        def generate(integer):
            diagnostics = []
            from .native_arithmetic import selected as arithmetic, apply as apply_arithmetic
            with arithmetic(options.arithmetic):
                if linked:
                    native=generate_linked(program,integer,prune_output=options.optimize,
                                           diagnostic_out=diagnostics,string_mode=options.string_mode)
                else:
                    native = try_generate_native(source, options.filename, integer,
                                                 unit=program.main,
                                                 prune_output=options.optimize, diagnostic_out=diagnostics,
                                                 string_mode=options.string_mode)
                    from .native_type_objects import requires_linking as type_requires_linking
                    if native is None and linked_fallback:
                        diagnostics = []
                        native = generate_linked(program,integer,prune_output=options.optimize,
                                                 diagnostic_out=diagnostics,string_mode=options.string_mode)
                    elif native is None and type_requires_linking(program, adapters=True):
                        # Adapter module classes alone do not select the linked
                        # backend, but it remains the general path for programs
                        # the scalar backend cannot lower.
                        # Its rejections are the more specific ones for these
                        # programs, as they were before adapters stopped linking.
                        linked_diagnostics = []
                        native = generate_linked(program,integer,prune_output=options.optimize,
                                                 diagnostic_out=linked_diagnostics,string_mode=options.string_mode)
                        if native is not None or linked_diagnostics:diagnostics = linked_diagnostics
                native = apply_arithmetic(native, integer)
            return native, diagnostics
        native, diagnostics = generate(integer)
        if native is None and integer != options.integer:
            integer = options.integer
            native, diagnostics = generate(integer)
        from .native_wide_ints import program_enabled, disabled as wide_disabled
        if native is None and program_enabled(program, integer):
            # Exact wide integers are not lowered for every operation yet; such
            # a program keeps the fixed-width wrapping of its integer mode.
            with wide_disabled():
                native, diagnostics = generate(integer)
        if native is None:
            return TranspileResult(None, tuple(diagnostics) or (Diagnostic(
                "Cannot lower program analysis: native generation returned without a supported operation/storage path or a specific rejection context.",
                options.filename, code="E006"),))
        if options.compact:
            from .rust_compact import compact, unobserved_messages
            native = compact(native, unobserved_messages(program.units))
        source_map = program.source_map
        return TranspileResult(add_header(native, source, options, "native"), source_map=source_map, backend="native")
    except CompilationError as exc:
        return TranspileResult(None, (exc.diagnostic,))
    except (OSError, UnicodeError) as exc:
        return TranspileResult(None, (Diagnostic(str(exc), options.filename, code="E005"),))


def _non_ascii_text_literal(source):
    import ast
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return False
    # A bare string statement, such as a docstring, is never seen as text by the
    # program unless it reads __doc__.
    reads_doc = any(isinstance(node, ast.Name) and node.id == "__doc__"
                    or isinstance(node, ast.Attribute) and node.attr == "__doc__" for node in ast.walk(tree))
    unseen = set() if reads_doc else {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)}
    return any(isinstance(node, ast.Constant) and isinstance(node.value, str) and not node.value.isascii()
               and id(node) not in unseen for node in ast.walk(tree))
