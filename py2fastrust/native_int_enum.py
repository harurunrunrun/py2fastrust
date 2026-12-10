"""Closed module-level IntEnum classes with typed singleton members."""

import ast
from dataclasses import dataclass


@dataclass(frozen=True)
class EnumClass:
    index: int
    _native_immutable_value = True
    _native_stored_reference = True

    @property
    def _native_kind_tag(self):
        return f'int_enum_class_{self.index}'


@dataclass(frozen=True)
class EnumMember:
    index: int
    _native_int_enum_member = True
    _native_immutable_value = True
    _native_stored_reference = True

    @property
    def _native_kind_tag(self):
        return f'int_enum_member_{self.index}'

    @property
    def rust(self):
        return f'NativeIntEnum_{self.index}'


@dataclass
class Definition:
    node: ast.ClassDef
    index: int
    values: list
    names: dict

    @property
    def kind(self):
        return EnumClass(self.index)


class EnumAdapter:
    NAMES = frozenset({'IntEnum'})
    TYPES = NAMES

    @staticmethod
    def analyze(model, plan, node, identity, metadata, positional, keywords, environment, *, factory):
        from .native_classes import ClassUnsupported
        raise ClassUnsupported(node, 'the functional IntEnum constructor needs a runtime enum schema; '
                               'module-level class definitions with literal members are implemented',
                               proof='native IntEnum declaration')


def _base(model, unit, node):
    if len(node.bases) != 1:return False
    expression = node.bases[0]
    name = expression.value if isinstance(expression,ast.Attribute) else expression
    if not isinstance(name,ast.Name):return False
    key = model.unit.resolved_names.get(id(name))
    for statement in unit.tree.body:
        if statement is node:break
        if not isinstance(statement,(ast.Import,ast.ImportFrom)):continue
        for binding in model.unit.import_bindings(statement):
            if binding.name == key and binding.module == 'enum':
                if not model.module_linker.modules['enum'].native_adapter:return False
                if isinstance(expression,ast.Attribute) and (expression.attr != 'IntEnum' or binding.exported_name is not None):return False
                if isinstance(expression,ast.Name) and binding.exported_name != 'IntEnum':return False
                from .native_class_inheritance import _rebound
                from .native_classes import ClassUnsupported
                if _rebound(model,unit,key,binding.node):
                    raise ClassUnsupported(expression, 'this IntEnum base binding can be replaced by source code',
                                           proof='canonical static IntEnum base')
                return True
    return False


def discover(model, unit, node):
    from .native_classes import Cell, ClassUnsupported
    if not _base(model,unit,node):return False
    if node.keywords or node.decorator_list or node.type_params:
        raise ClassUnsupported(node, 'native IntEnum accepts one canonical base without decorators or keywords',
                               proof='native IntEnum declaration')
    names,values,first = {},[],{}
    for statement in node.body:
        if isinstance(statement,ast.Pass):continue
        if isinstance(statement,ast.Expr) and isinstance(statement.value,ast.Constant) and isinstance(statement.value.value,str):continue
        if not isinstance(statement,ast.Assign) or len(statement.targets) != 1 or not isinstance(statement.targets[0],ast.Name):
            raise ClassUnsupported(statement, 'IntEnum body needs a literal integer or earlier member assignment',
                                   proof='closed IntEnum member declaration')
        name = statement.targets[0].id
        if name in names or name.startswith('_'):
            raise ClassUnsupported(statement, 'IntEnum member redefinition or reserved names need the Enum namespace protocol',
                                   proof='unique ordinary enum member names')
        value = statement.value
        if isinstance(value,ast.Name) and value.id in names:
            number = values[names[value.id]][1]
        else:
            try:number = ast.literal_eval(value)
            except (TypeError,ValueError,SyntaxError):
                raise ClassUnsupported(value,'IntEnum member construction needs a literal integer or earlier enum member',
                                       proof='closed IntEnum member value') from None
            if type(number) not in (int,bool):
                raise ClassUnsupported(value,'native IntEnum member values must be builtin integers',
                                       proof='native IntEnum identifier')
            number = int(number)
        if number not in first:
            first[number] = len(values)
            values.append((name,number))
        names[name] = first[number]
    registry = model.__dict__.setdefault('int_enums',{})
    definition = Definition(node,model.unit.ordinal(node),values,names)
    registry[definition.index] = definition
    key = model.definition_name(node)
    model.namespace.incoming.setdefault(key,{})[('class_definition',definition.index)] = Cell(definition.kind)
    model.namespace.active.add(key)
    return True


def declaration(model, node):
    if isinstance(node,ast.ClassDef) and getattr(model,'int_enums',None):
        return model.int_enums.get(model.unit.ordinal(node))
    return None


def bind(model, plan, node, environment):
    from .native_classes import Cell
    definition = declaration(model,node)
    if definition is None:return False
    model.bind_name(plan,node,Cell(definition.kind),environment)
    return True


def publish(emitter, node):
    from .native_classes import Expression
    definition = declaration(emitter.model,node)
    if definition is None:return None
    code = emitter.assign_name(node,Expression('()',definition.kind))
    from .native_globals_view import store
    return code + store(emitter,node)


def attribute(model, plan, node, receiver):
    from .native_classes import ClassUnsupported, shape
    kind = shape(receiver)
    if isinstance(kind,EnumClass):
        spec = model.int_enums[kind.index]
        if node.attr in spec.names:return model.cell(plan,node,EnumMember(kind.index))
        if node.attr == '__name__':return model.cell(plan,node,'str')
    elif isinstance(kind,EnumMember):
        if node.attr == 'name':return model.cell(plan,node,'str')
        if node.attr == 'value':return model.cell(plan,node,'int')
    else:return None
    raise ClassUnsupported(node, f'IntEnum attribute {node.attr!r} needs the enum descriptor/metadata protocol',
                           proof='native IntEnum member attributes')


def emit_attribute(emitter, node, receiver):
    from .native import _string
    from .native_classes import Expression
    kind = receiver.kind
    if isinstance(kind,EnumClass):
        spec = emitter.model.int_enums[kind.index]
        if node.attr == '__name__':
            return Expression('{let _='+receiver.code+';NativeText::from('+_string(spec.node.name)+')}', 'str')
        member = EnumMember(kind.index)
        return Expression('{let _='+receiver.code+';'+member.rust+'('+str(spec.names[node.attr])+')}',member)
    if isinstance(kind,EnumMember):
        if node.attr == 'value':return as_int(receiver)
        if node.attr == 'name':
            return Expression('NativeText::from(enum_name_'+str(kind.index)+'('+receiver.code+'))','str')
    return None


def as_int(value):
    from .native_classes import Expression
    if isinstance(value.kind,EnumMember):
        return Expression('enum_value_'+str(value.kind.index)+'('+value.code+')','int')
    return value


def show(emitter, value, representation):
    from .native import _string
    kind = value.kind
    if isinstance(kind,EnumClass):
        spec = emitter.model.int_enums[kind.index]
        return '{let _='+value.code+';'+_string(f"<enum '{spec.node.name}'>")+'.to_owned()}'
    if isinstance(kind,EnumMember):
        if not representation:return '('+as_int(value).code+').to_string()'
        name = emitter.model.int_enums[kind.index].node.name
        return 'format!('+_string('<'+name+'.{}: {}>')+',enum_name_'+str(kind.index)+'('+value.code+'),'+as_int(value).code+')'
    return None


def runtime(model, emitter):
    from .native import _string
    declarations = []
    for spec in getattr(model,'int_enums',{}).values():
        kind = EnumMember(spec.index)
        declarations.append(f'#[derive(Clone,Copy)]struct {kind.rust}(u32);')
        values = ','.join(f'{i}=>{emitter.literal(value)}' for i,(_,value) in enumerate(spec.values))
        names = ','.join(f'{i}=>{_string(name)}' for i,(name,_) in enumerate(spec.values))
        for output,clauses,method in [('NativeInt',values,'value'),("&'static str",names,'name')]:
            arms = (clauses+',' if clauses else '') + '_=>unreachable!()'
            declarations.append(f'fn enum_{method}_{spec.index}(value:{kind.rust})->{output}{{match value.0{{{arms}}}}}')
    return '\n'.join(declarations)


def analyze_call(model, plan, node, enum, positional, keywords):
    from .native_classes import ClassUnsupported, shape
    from .native_types import alternatives
    if keywords or len(positional) != 1:
        raise ClassUnsupported(node, 'native IntEnum lookup takes one positional integer value',
                               proof='native IntEnum lookup arguments')
    value = shape(positional[0])
    if value is None and not model.final:return model.cell(plan,node)
    if any(kind not in {'int','bool','int_bool'} and not isinstance(kind,EnumMember) for kind in alternatives(value)):
        raise ClassUnsupported(node, 'native IntEnum lookup implements builtin integer and IntEnum values',
                               types=(('value',value),), proof='native IntEnum lookup key')
    return model.cell(plan,node,EnumMember(enum.index),identity=('int_enum_lookup',enum.index))


def emit_call(emitter, node, enum, code, value, wanted):
    from .native import _string
    from .native_class_builtins import _error
    from .native_classes import Expression
    from .native_unions import project, union_kind
    definition = emitter.model.int_enums[enum.index]
    member = EnumMember(enum.index)

    def lookup(kind,text):
        number = emitter.fresh()
        raw = emitter.number(Expression(text,kind))
        name = _string('ValueError: {} is not a valid '+definition.node.name)
        message = f'format!({name},{number})'
        failure = _error(emitter,node,member,message).code
        branches = ''.join(f'if {number}=={emitter.literal(integer)}{{{member.rust}({index})}}else '
                           for index,(_,integer) in enumerate(definition.values))
        result = '{let '+number+'='+raw+';'+branches+'{'+failure+'}}'
        return emitter.encoded(result,member,wanted,node).code

    selected = project(value.kind,value.code,lookup) if union_kind(value.kind) else lookup(value.kind,value.code)
    return '{let _='+code+';'+selected+'}'
