"""Keep the zero-iteration entry bindings separate from loop targets."""


def header(model, entry, feedback, node):
    from .native_classes import Environment
    # Joining an absent feedback edge may return entry itself. Binding a loop
    # target must change only the header map; shared payload cells stay shared.
    return Environment(model.join(entry, feedback, node, "loop_header"))



def first_iteration(model,plan,iterable,environment):
    """Prove that normal iteration over this original expression begins."""
    import ast
    from .literal_semantics import Literal,integer_policy
    from .references import BuiltinIdentity

    if isinstance(iterable,(ast.List,ast.Tuple,ast.Set)):
        return any(not isinstance(item,ast.Starred) for item in iterable.elts)
    if isinstance(iterable,ast.Dict):
        return any(item is not None for item in iterable.keys)
    if isinstance(iterable,ast.Constant) and type(iterable.value) in {str,bytes}:
        return bool(iterable.value)
    if (not isinstance(iterable,ast.Call) or not isinstance(iterable.func,ast.Name)
            or iterable.keywords or not 1<=len(iterable.args)<=3
            or model.builtin_identity(plan,iterable.func,environment)!=BuiltinIdentity('range')):
        return False

    bits={'i64':64,'i128':128,'bigint':0}[model.integer]
    policy=integer_policy(bits)
    args=[]
    for arg in iterable.args:
        negative=isinstance(arg,ast.UnaryOp) and isinstance(arg.op,ast.USub)
        atom=(arg.operand if isinstance(arg,ast.UnaryOp) and isinstance(arg.op,(ast.UAdd,ast.USub)) else arg)
        literal=Literal.from_ast(atom)
        if literal is None or literal.kind not in {'int','bool'}:
            return False
        value=policy.normalize(literal.value)
        args.append(policy.normalize(-value) if negative else value)
    start,stop=(0,args[0]) if len(args)==1 else args[:2]
    step=args[2] if len(args)==3 else 1
    return start<stop if step>0 else step<0 and start>stop
