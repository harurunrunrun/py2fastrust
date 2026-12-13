"""Canonical operator callables share original typed operations."""
import ast
from dataclasses import dataclass

from .native_operator_items import NAMES as ITEM_OPERATIONS

OPERATIONS={'add':ast.Add,'sub':ast.Sub,'mul':ast.Mult,'and_':ast.BitAnd,'or_':ast.BitOr,
            'xor':ast.BitXor,'lshift':ast.LShift,'rshift':ast.RShift,
            'floordiv':ast.FloorDiv,'mod':ast.Mod,'truediv':ast.Div}
MATRIX_OPERATIONS=frozenset({'matmul','imatmul'})


@dataclass
class OperatorCall:
    result:object
    error:str|None=None


# Two-argument rich comparisons, identity tests and containment (operator.lt is `a < b`,
# operator.contains(a, b) is `b in a`).
COMPARISONS={'lt':ast.Lt,'le':ast.LtE,'eq':ast.Eq,'ne':ast.NotEq,'gt':ast.Gt,'ge':ast.GtE,
             'is_':ast.Is,'is_not':ast.IsNot,'contains':ast.In}
# One-argument identity tests against None (operator.is_none, CPython 3.14).
NONE_TESTS={'is_none':ast.Is,'is_not_none':ast.IsNot}
# One-argument arithmetic (PyNumber_Negative/Positive/Invert).
UNARY={'neg':(ast.USub,'-'),'pos':(ast.UAdd,'+'),'invert':(ast.Invert,'~'),'inv':(ast.Invert,'~')}


class OperatorAdapter:
    NAMES=frozenset(OPERATIONS)|MATRIX_OPERATIONS|ITEM_OPERATIONS|{'itemgetter','index','attrgetter','methodcaller','length_hint'}|frozenset(NONE_TESTS)|frozenset(UNARY)|frozenset(COMPARISONS)
    TYPES=frozenset()

    @staticmethod
    def analyze(model,plan,node,identity,metadata,positional,keywords,environment,*,factory):
        if identity.name in ITEM_OPERATIONS:
            from .native_operator_items import analyze
            return analyze(model,plan,node,identity.name,metadata,positional,keywords,environment,factory)
        if identity.name=='length_hint':
            from .native_operator_length_hint import analyze
            return analyze(model,plan,node,positional,keywords,environment,factory)
        if identity.name in {'attrgetter','methodcaller'}:
            from .native_operator_selectors import create
            return create(model,plan,node,identity.name,metadata,positional,keywords,factory)
        if identity.name=='itemgetter':
            from .native_itemgetter import create
            return OperatorCall(*create(model,plan,node,positional,keywords,factory))
        error=None
        if identity.name=='index':
            # operator.index(a) is PyNumber_Index: builtin ints (bool included) give an exact int.
            if keywords:error='TypeError: _operator.index() takes no keyword arguments'
            elif len(positional)!=1:error=f'TypeError: _operator.index() takes exactly one argument ({len(positional)} given)'
            if error:return OperatorCall(factory('none'),error)
            from .native_classes import shape,domain,ClassUnsupported
            from .native_types import alternatives
            for kind in alternatives(shape(positional[0]))or():
                if domain(kind)=='object':
                    raise ClassUnsupported(node,'operator.index() of a source object needs its __index__ protocol; builtin values are implemented',types=(('value',kind),),proof='operator.index __index__ protocol')
            return OperatorCall(factory('int'))
        if identity.name in UNARY:
            if keywords:error=f'TypeError: _operator.{identity.name}() takes no keyword arguments'
            elif len(positional)!=1:error=f'TypeError: _operator.{identity.name}() takes exactly one argument ({len(positional)} given)'
            if error:return OperatorCall(factory('none'),error)
            from .native_classes import shape,ClassUnsupported,Cell
            from .native_types import alternatives
            operator=UNARY[identity.name][0]()
            custom=model.operators.unary(plan,node,operator,positional[0],environment)
            if custom is not None:return OperatorCall(custom)
            result=factory()
            for kind in alternatives(shape(positional[0]))or():
                if kind in {'int','bool','int_bool'}:model.contribute(result,Cell('int'),node)
                elif kind=='float'and not isinstance(operator,ast.Invert):model.contribute(result,Cell('float'),node)
                elif kind in {'float','str','bytes','none','list','tuple'}:continue
                else:
                    raise ClassUnsupported(node,'operator.'+identity.name+'() on this value needs its unary special method; builtin numbers and source classes are implemented',types=(('value',kind),),proof='operator unary protocol')
            from .native_types import EMPTY
            if shape(result)is None:model.contribute(result,Cell(EMPTY),node)
            return OperatorCall(result)
        if identity.name in NONE_TESTS:
            if keywords:error=f'TypeError: _operator.{identity.name}() takes no keyword arguments'
            elif len(positional)!=1:error=f'TypeError: _operator.{identity.name}() takes exactly one argument ({len(positional)} given)'
            return OperatorCall(factory('none'if error else'bool'),error)
        if keywords:error=f'TypeError: _operator.{identity.name}() takes no keyword arguments'
        elif len(positional)!=2:error=f'TypeError: {identity.name} expected 2 arguments, got {len(positional)}'
        if error:return OperatorCall(factory('none'),error)
        if identity.name in COMPARISONS:
            from .native_classes import shape,domain,ClassUnsupported
            from .native_types import alternatives
            for value in positional:
                kinds=alternatives(shape(value))
                if kinds==(None,)and not model.final:return OperatorCall(factory('bool'))
                if any(domain(kind)=='object'for kind in kinds):
                    raise ClassUnsupported(node,'operator.'+identity.name+'() on a source object needs its rich comparison or __contains__ special method dispatch; builtin values are implemented',
                                           types=(('value',shape(value)),),proof='operator comparison protocol')
            model.exceptions.require(node)
            return OperatorCall(factory('bool'))
        if identity.name in MATRIX_OPERATIONS:
            result=model.operators.binary(plan,node,ast.MatMult,*positional,environment,identity=('operator',identity),
                                          inplace=identity.name=='imatmul')
            return OperatorCall(result)
        return OperatorCall(model.binary(plan,node,OPERATIONS[identity.name](),*positional,identity=('operator',identity),environment=environment))

    @staticmethod
    def emit(emitter,node,identity,record,positional,keywords):
        from .native import _string
        from .native_classes import Expression,shape
        wanted=shape(record.result)
        if record.error is not None:return Expression(emitter.at('Err::<'+emitter.rust_type(wanted)+',String>('+_string(record.error)+'.to_owned())',node),wanted)
        if identity.name in ITEM_OPERATIONS:
            from .native_operator_items import emit
            return emit(emitter,node,identity.name,record,positional)
        if identity.name=='length_hint':
            from .native_operator_length_hint import emit
            return emit(emitter,node,positional)
        if identity.name in {'attrgetter','methodcaller'}:
            from .native_operator_selectors import emit_create
            return emit_create(emitter,record,positional,keywords)
        if identity.name=='itemgetter':
            from .native_itemgetter import emit_create
            return emit_create(emitter,node,positional)
        if identity.name=='index':
            from .native_unions import project,union_kind
            from .native_class_builtins import _type_name
            def branch(kind,code):
                value=Expression('('+code+').clone()',kind)
                if kind in {'int','bool','int_bool'}:return emitter.coerce(Expression(emitter.number(value),'int'),wanted,node)
                message='format!("TypeError: \'{}\' object cannot be interpreted as an integer",'+_type_name(emitter,value,node)+')'
                return emitter.at('Err::<'+emitter.rust_type(wanted)+',String>('+message+')',node)
            value=positional[0]
            return Expression(project(value.kind,value.code,branch)if union_kind(value.kind)else branch(value.kind,value.code),wanted)
        if identity.name in UNARY:
            from .native_unions import project,union_kind
            from .native_class_builtins import _type_name
            operator,symbol=UNARY[identity.name][0](),UNARY[identity.name][1]
            custom=emitter.model.operators.emit_unary(emitter,node,operator,positional[0],wanted)
            if custom is not None:return custom
            def branch(kind,code):
                value=Expression('('+code+').clone()',kind)
                if kind in {'int','bool','int_bool'}or kind=='float'and not isinstance(operator,ast.Invert):
                    return emitter.unary_builtin(operator,value,node,wanted).code
                message='format!("TypeError: bad operand type for unary '+symbol+': \'{}\'",'+_type_name(emitter,value,node)+')'
                return emitter.at('Err::<'+emitter.rust_type(wanted)+',String>('+message+')',node)
            value=positional[0]
            return Expression(project(value.kind,value.code,branch)if union_kind(value.kind)else branch(value.kind,value.code),wanted)
        if identity.name in NONE_TESTS:
            code=emitter.comparison(NONE_TESTS[identity.name](),positional[0],Expression('()','none'),node)
            return Expression(emitter.coerce(Expression(code,'bool'),wanted,node),wanted)
        if identity.name in COMPARISONS:
            left,right=positional if identity.name!='contains'else reversed(positional)
            code=emitter.comparison(COMPARISONS[identity.name](),left,right,node)
            # A comparison block bound first never becomes a braced tail expression.
            held=emitter.fresh()
            return Expression(emitter.coerce(Expression('{let '+held+':bool='+code+';'+held+'}','bool'),wanted,node),wanted)
        if identity.name in MATRIX_OPERATIONS:
            return emitter.model.operators.emit_binary(emitter,ast.MatMult,*positional,node,wanted,identity=('operator',identity))
        return emitter.binary(OPERATIONS[identity.name](),*positional,node,wanted,identity=('operator',identity))
