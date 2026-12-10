"""Loop exhaustion edges and cleanup-aware native break transfers."""
import ast


def requires_frames(unit,analysis,integer="i64",*,literal=True):
    """Whether a reached loop has an else clause or, with ``literal``, a literal test.

    The scalar backend lowers literal-test loops as well; frame selection
    keeps them as a relaxed reason, so frames remain the fallback.
    """
    reached={site for facts in analysis.scopes.values()for site in facts.expressions}
    from .native_assertions import literal_truth
    bits=0 if integer=='bigint'else 128 if integer=='i128'else 64
    return any(isinstance(node,(ast.For,ast.While))
               and (node.orelse or literal and isinstance(node,ast.While)and literal_truth(node.test,bits)is not None)
               and unit.ordinal(node.iter if isinstance(node,ast.For)else node.test)in reached
               for node in ast.walk(unit.tree))


def condition(model,node):
    # Literal tests are total and cannot change between iterations. An always-
    # true loop has no exhaustion edge, even when its source has no else.
    # Reached break edges are collected separately by Model.block.
    if not isinstance(node,ast.While):return None
    from .native_assertions import literal_truth
    bits=0 if model.integer=='bigint'else 128 if model.integer=='i128'else 64
    return literal_truth(node.test,bits)


def tests_none(model,plan,node):
    """Use exact None identity facts while keeping the original test evaluation."""
    from .native_classes import shape
    test=node.test
    if not isinstance(test,ast.Compare) or len(test.ops)!=1:return None
    operator=test.ops[0]
    if not isinstance(operator,(ast.Is,ast.IsNot)):return None
    left=model.records.get((plan.index,id(test.left)))
    right=model.records.get((plan.index,id(test.comparators[0])))
    if left is not None and right is not None and shape(left)==shape(right)=='none':
        return isinstance(operator,ast.Is)
    return None


def _own_break(nodes):
    for node in nodes:
        if isinstance(node,ast.Break):return True
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef,ast.Lambda)):continue
        if isinstance(node,(ast.For,ast.AsyncFor,ast.While)):
            if _own_break(node.orelse):return True
        elif _own_break(ast.iter_child_nodes(node)):return True
    return False


def enter(emitter,node,label):
    if not hasattr(emitter,'loop_else_flags'):emitter.loop_else_flags={}
    needed=bool(node.orelse)and condition(emitter.model,node)is not True and _own_break(node.body)
    flag=emitter.fresh()if needed else None
    emitter.loop_else_flags[label]=flag
    return f'let mut {flag}=true;'if flag is not None else''


def leave(emitter,node,label):
    flag=emitter.loop_else_flags.pop(label)
    if not node.orelse or condition(emitter.model,node)is True:return ''
    body=emitter.statements(node.orelse)
    return f'if {flag}{{{body}}}'if flag is not None and body else body


def transfer(emitter,continuing):
    if not emitter.loops:return 'unreachable!("loop transfer contradicts lexical scope")'
    label=emitter.loops[-1]
    control=('continue'if continuing else'break')+" '"+label
    flag=getattr(emitter,'loop_else_flags',{}).get(label)
    if not continuing and flag is not None:return '{'+flag+'=false;'+control+';}'
    return control
