"""Literal functional NamedTuple factories carry nominal record declarations."""
import ast
from dataclasses import dataclass
from keyword import iskeyword
from types import SimpleNamespace

from .call_semantics import CallBindingError,FunctionSignature
from .native_named_tuples import RecordTag,_plain_type_expression
from .native_types import EMPTY,tuple_code


@dataclass(eq=False)
class FunctionalRecord:
    nominal_key:str
    nominal_name:str
    names:tuple
    cells:tuple
    signature:FunctionSignature

    _native_functional_named_tuple=True
    _native_stored_reference=True
    _native_reference_cloneable=True
    _native_python_type_name='type'
    rust='()'

    @property
    def _native_kind_tag(self):return 'functional_named_tuple_'+self.nominal_key

    @property
    def tag(self):return RecordTag(self)

    def kind(self):
        from .native_classes import shape
        return self.tag.kind(shape(cell) for cell in self.cells)


@dataclass
class Construction:
    result:object
    error:str|None=None


def _literal_name(node):
    return node.value if isinstance(node,ast.Constant) and type(node.value) is str else None


def _identifier(name):return name is not None and name.isidentifier() and not iskeyword(name)


def analyze_factory(model,plan,node,positional,keywords,environment,*,factory,typed):
    from .native_classes import Cell,ClassUnsupported
    parent=model.unit.parents.get(id(node))
    if (not model.is_module_plan(plan) or not isinstance(parent,ast.Assign) or parent.value is not node
            or parent not in plan.node.body or keywords or len(positional)!=2 or len(node.args)!=2):
        raise ClassUnsupported(node,'functional named tuple needs an unconditional module assignment with '
                               'a literal typename and field specification',
                               proof='closed named-tuple factory declaration')
    name=_literal_name(node.args[0])
    if not _identifier(name):
        raise ClassUnsupported(node.args[0],'named tuple typename is not a valid literal Python identifier',
                               proof='legal nominal named-tuple type name')
    fields=node.args[1]
    names=[]
    if not typed and _literal_name(fields) is not None:
        names.extend(fields.value.replace(',',' ').split())
    elif isinstance(fields,(ast.List,ast.Tuple)):
        for field in fields.elts:
            if typed:
                if not (isinstance(field,(ast.List,ast.Tuple)) and len(field.elts)==2
                        and _plain_type_expression(model,plan,field.elts[1],environment)):
                    raise ClassUnsupported(field,'typing.NamedTuple needs literal (field name, builtin type) pairs',
                                           proof='closed annotated named-tuple fields')
                field=field.elts[0]
            names.append(_literal_name(field))
    else:
        raise ClassUnsupported(fields,'functional named tuple field names need a literal ordered sequence',
                               proof='closed ordered named-tuple fields')
    if any(not _identifier(item) or item.startswith('_') for item in names) or len(set(names))!=len(names):
        raise ClassUnsupported(fields,'functional named tuple fields must be unique identifiers without leading underscores',
                               proof='legal canonical named-tuple field names')
    records=model.__dict__.setdefault('functional_named_tuple_factories',{})
    key=plan.index,id(node)
    if key not in records:
        signature=FunctionSignature.declaration(('_cls',*names))
        records[key]=FunctionalRecord('factory_'+str(model.unit.ordinal(node)),name,tuple(names),
                                      tuple(Cell() for _ in names),signature)
    return Construction(factory(records[key]))


def emit_factory(emitter,node,record):
    from .native_classes import Expression,shape
    return Expression('()',shape(record.result))


def analyze_call(model,plan,node,kind,arguments,positional,keywords,*,identity):
    from .native_aot_callables import binding_error
    from .native_classes import Cell
    try:
        bound=kind.signature.bind([Cell(kind),*positional],keywords).by_name
    except CallBindingError as error:
        target=SimpleNamespace(signature=kind.signature,node=node,qualified_name=kind.nominal_name+'.__new__')
        return Construction(model.cell(plan,node,EMPTY,identity=identity),
                            error=binding_error(target,arguments,error,implicit_count=1))
    for name,destination in zip(kind.names,kind.cells):
        model.contribute(destination,bound[name],node)
    return Construction(model.cell(plan,node,kind.tag,kind.cells,identity=identity))


def emit_call(emitter,node,kind,record,positional,keywords,wanted):
    from .native import _string
    from .native_class_builtins import _error
    from .native_classes import Expression
    if record.error:return _error(emitter,node,wanted,_string(record.error)+'.to_owned()').code
    bound=kind.signature.bind([Expression('()',kind),*positional],keywords).by_name
    value=kind.kind()
    code=tuple_code(emitter.coerce(bound[name],field,node) for name,field in zip(kind.names,value.fields))
    return emitter.coerce(Expression(code,value),wanted,node)
