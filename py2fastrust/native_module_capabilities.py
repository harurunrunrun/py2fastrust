"""Admit canonical standard exports to independently scoped native frames."""
import ast

LINKED_MODULES=frozenset({'itertools','typing','array','random','atexit','copy','string','time','os','dataclasses'})
LINKED_EXPORTS={'sys':frozenset({'argv','exit','stdout','stderr','maxsize','set_int_max_str_digits','get_int_max_str_digits'}),'collections':frozenset({'Counter','defaultdict'}),'functools':frozenset({'reduce','cmp_to_key'}),'operator':frozenset({'itemgetter','add','sub','mul','and_','or_','xor','lshift','rshift','floordiv','mod','truediv','is_none','is_not_none','index','neg','pos','invert','inv'}),'cmath':frozenset({'phase'})}
LINKED_IMPORTS={'sys':frozenset({'getrecursionlimit','setrecursionlimit'})}
FRAME_MODULES=frozenset({'heapq','bisect','math'})


def scalar_stdout_writes(unit):
    """Every stdout member read is a statement call stdout.write(one argument)."""
    parents={child:node for node in ast.walk(unit.tree)for child in ast.iter_child_nodes(node)}
    for node in ast.walk(unit.tree):
        if not(isinstance(node,ast.Attribute)and node.attr=='stdout'):continue
        method=parents.get(node);call=parents.get(method);statement=parents.get(call)
        if not(isinstance(method,ast.Attribute)and method.attr=='write'and isinstance(call,ast.Call)and call.func is method
               and len(call.args)==1 and not call.keywords and isinstance(statement,ast.Expr)):return False
    return True


def needs_linked_members(program,*,integer="i64",scalar_stdout=False):
    for unit in program.units:
        for imported in unit.imports:
            if imported.origin not in {'builtin','vendored'}:continue
            if imported.module in LINKED_MODULES:return True
            if imported.module in FRAME_MODULES or(imported.module=='collections'and('deque'in imported.names or not imported.names)):
                from .native_frame_selection import select_frames
                from .native import _Unsupported,_direct_diagnostic
                from .native_constraints import ConstraintFailure
                from .diagnostics import CompilationError
                try:required=select_frames(unit,integer=integer).required
                except (SyntaxError,_Unsupported,RecursionError,ConstraintFailure)as error:
                    raise CompilationError(_direct_diagnostic(unit.source,unit.filename,error,unit=unit))from None
                if required:return True
            exports=LINKED_EXPORTS.get(imported.module,frozenset())
            if exports.intersection(imported.names) or LINKED_IMPORTS.get(imported.module,frozenset()).intersection(imported.names):return True
            if exports and not imported.names:
                # Admission may be conservative for module arguments/aliases.
                # The linked binder still proves the actual receiver's canonical
                # module identity before a native member adapter is invoked.
                used={node.attr for node in ast.walk(unit.tree)if isinstance(node,ast.Attribute)and node.attr in exports}
                if scalar_stdout and imported.module=='sys'and used=={'stdout'}and scalar_stdout_writes(unit):continue
                if used:return True
    return False
