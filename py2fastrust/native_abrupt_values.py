"""Eager value construction cannot succeed after an uninhabited operand.

EMPTY records an expression with no normal result, not a Python None value.
Original expressions still run in order and raise their original exceptions.
"""
import ast
from .native_types import EMPTY,EmptyType


def requires_attribute_frames(unit,analysis):
    for node in ast.walk(unit.tree):
        if not isinstance(node,ast.Attribute)or not isinstance(node.ctx,ast.Load):continue
        ordinal=unit.ordinal(node.value)
        if any(isinstance(facts.expressions.get(ordinal),EmptyType)
               for facts in analysis.scopes.values()):return True
    return False


def empty(value):
    from .native_classes import shape
    return isinstance(shape(value),EmptyType)


def mark(model):
    model.native_abrupt_values_used=True


def bottom(model,plan,node):
    from .native_classes import Cell
    cells=getattr(model,'abrupt_value_cells',None)
    if cells is None:cells=model.abrupt_value_cells={}
    value=cells.setdefault((plan.index,id(node)),Cell(EMPTY))
    mark(model)
    return model.remember(plan,node,value)


def analyze_tuple(model,plan,node,environment):
    prefixes=getattr(model,'abrupt_tuple_prefixes',None)
    if prefixes is None:prefixes=model.abrupt_tuple_prefixes={}
    key=plan.index,id(node)
    prefixes.pop(key,None)
    if any(isinstance(child,ast.Starred)for child in node.elts):
        from .native_starred_displays import analyze_tuple as starred_tuple
        return starred_tuple(model,plan,node,environment)
    values=[]
    for index,child in enumerate(node.elts):
        value=model.expression(plan,child,environment);values.append(value)
        if empty(value):
            prefixes[key]=index+1;mark(model)
            return bottom(model,plan,node)
    return model.cell(plan,node,'tuple',tuple(values))


def emit_tuple(emitter,node,wanted):
    from .native_classes import Expression
    count=getattr(emitter.model,'abrupt_tuple_prefixes',{}).get((emitter.plan.index,id(node)))
    if count is None:return None
    setup=''
    for child in node.elts[:count]:
        before,value=emitter.capture(emitter.expression(child));setup+=before
    return Expression('{'+setup+emitter.coerce(value,wanted,node)+'}',wanted)


def emit_statement(emitter,node):
    if isinstance(node, ast.AugAssign):
        # An abrupt target read never reaches the right operand or a store.
        # Emit that original read before selecting a writable place.
        operand = node.target
        value = emitter.model.augmented.get((emitter.plan.index, id(node)))
    elif isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
        operand = node.value
        value = emitter.model.records.get((emitter.plan.index, id(operand)))
    else:
        return None
    if value is None or not empty(value):return None
    return emitter.expression(operand).code+';'


def subscript_operand(model,plan,node,value,position):
    sites=getattr(model,'abrupt_subscript_operands',None)
    if sites is None:sites=model.abrupt_subscript_operands={}
    key=plan.index,id(node)
    if position==1:sites.pop(key,None)
    if not empty(value):return None
    sites[key]=position;mark(model)
    return bottom(model,plan,node)


def emit_subscript(emitter,node,wanted):
    from .native_classes import Expression
    count=getattr(emitter.model,'abrupt_subscript_operands',{}).get((emitter.plan.index,id(node)))
    if count is None:return None
    setup,value=emitter.capture(emitter.expression(node.value))
    if count==2:
        more,value=emitter.capture(emitter.expression(node.slice));setup+=more
    return Expression('{'+setup+emitter.coerce(value,wanted,node)+'}',wanted)


def attribute_operand(model,plan,node,receiver):
    sites=getattr(model,'abrupt_attribute_operands',None)
    if sites is None:sites=model.abrupt_attribute_operands=set()
    key=plan.index,id(node)
    sites.discard(key)
    if not empty(receiver):return None
    sites.add(key)
    return bottom(model,plan,node)


def emit_attribute(emitter,node,wanted):
    from .native_classes import Expression
    if(emitter.plan.index,id(node))not in getattr(emitter.model,'abrupt_attribute_operands',()):return None
    setup,receiver=emitter.capture(emitter.expression(node.value))
    return Expression('{'+setup+emitter.coerce(receiver,wanted,node)+'}',wanted)
