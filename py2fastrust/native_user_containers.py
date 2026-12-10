"""Nominal collections wrappers over independently constructed typed data."""

from dataclasses import dataclass

from .references import BuiltinIdentity


NAMES = frozenset({'UserDict', 'UserList', 'UserString'})
METHOD_ARITIES = {
    'UserList': {'append': (1,), 'clear': (0,), 'insert': (2,), 'pop': (0, 1), 'reverse': (0,)},
    'UserDict': {'clear': (0,), 'get': (1, 2)},
}


@dataclass(eq=False)
class Record:
    index: int
    name: str
    data: object

    @property
    def rust(self):
        return f'NativeUserContainer_{self.index}'


@dataclass(frozen=True)
class UserContainer:
    record: Record

    _native_reference_cloneable = True
    _native_stored_reference = True

    @property
    def _native_kind_tag(self):
        return f'user_container_{self.record.index}'

    @property
    def _native_python_name(self):
        return f'collections.{self.record.name}'

    @property
    def _native_python_type_name(self):
        return self.record.name


def data_cell(value, name=None):
    from .native_classes import shape

    kind = shape(value)
    if isinstance(kind, UserContainer) and (name is None or kind.record.name == name):
        return kind.record.data
    return value


def data_value(value, name=None):
    from .native_classes import Expression, shape

    kind = value.kind
    if isinstance(kind, UserContainer) and (name is None or kind.record.name == name):
        return Expression(f'(({value.code}).0).clone()', shape(kind.record.data))
    return value


def guard_dict_keys(node, data, *queries):
    from .native_class_mappings import key_pending, key_supported
    from .native_classes import ClassUnsupported, shape

    stored = shape(data).record.key
    for cell in (stored, *queries):
        key = shape(cell)
        if not key_pending(key) and not key_supported(key):
            raise ClassUnsupported(node, 'UserDict requires its Python membership and lookup callback sequence for this key',
                                   types=(('key',key),),proof='side-effect-free typed UserDict key protocol')


def analyze_constructor(model, plan, node, name, positional, keywords, environment, factory):
    from .native_class_builtins import analyze
    from .native_classes import ClassUnsupported, shape
    from .native_linked_members import MemberCall

    keyword = {'UserList': 'initlist', 'UserString': 'seq'}.get(name)
    if len(positional) > 1 or keyword is not None and (
        any(key != keyword for key, _ in keywords) or positional and keywords
    ):
        raise ClassUnsupported(node, f'{name} construction needs its ordinary optional/required argument binding',
                               proof=f'{name} constructor signature')
    if name == 'UserString' and not positional and not keywords:
        return MemberCall(factory('none'), "TypeError: UserString.__init__() missing 1 required positional argument: 'seq'")

    arguments = list(positional)
    if keyword is not None and keywords:
        arguments = [keywords[0][1]]
        keywords = ()
    if arguments and shape(arguments[0]) is None and not model.final:
        return MemberCall(factory())
    if arguments:
        arguments[0] = data_cell(arguments[0], name)
        if shape(arguments[0]) == 'none' and name != 'UserString':
            arguments = []

    records = model.__dict__.setdefault('user_container_records', {})
    key = plan.index, id(node), name
    target = {'UserDict': 'dict', 'UserList': 'list', 'UserString': 'str'}[name]
    cell = lambda tag=None, args=():model.cell(plan,node,tag,args,identity=('user_container_data',name))
    if target == 'dict':
        data = model.mappings.analyze_builtin(plan,node,target,arguments,keywords,environment,cell)
        guard_dict_keys(node,data)
    else:
        data = analyze(model,plan,node,BuiltinIdentity(target),arguments,keywords,environment,factory=cell)
    if key not in records:
        records[key] = Record(len(records),name,data)
    return MemberCall(factory(UserContainer(records[key])))


def emit_constructor(emitter, node, name, record, positional, keywords):
    from .native import _string
    from .native_class_builtins import _error, emit
    from .native_classes import Expression, shape

    kind = shape(record.result)
    if record.error:
        return _error(emitter,node,kind,_string(record.error)+'.to_owned()')
    output = shape(kind.record.data)
    if name != 'UserDict' and keywords:
        positional, keywords = [keywords[0][1]], ()
    arguments = [data_value(value,name) for value in positional]
    before = ''
    if arguments and arguments[0].kind == 'none' and name != 'UserString':
        before = f'let _={arguments.pop().code};'
    # Observe the source handle once before a copy consumes its entries.
    if arguments:
        captured, source = emitter.capture(arguments[0])
        before += captured
        arguments[0] = source
    if name == 'UserDict':
        data = emitter.model.mappings.emit_builtin(emitter,node,'dict',arguments,dict(keywords),output)
    else:
        target = 'list' if name == 'UserList' else 'str'
        data = emit(emitter,node,BuiltinIdentity(target),arguments,{},output,output)
    storage, backing = emitter.capture(data)
    return Expression('{' + before + storage + f'Rc::new({kind.record.rust}({backing.code}))' + '}',kind)


def analyze_attribute(model, plan, node, owner):
    from .native_classes import ClassUnsupported, shape

    if not isinstance(shape(owner), UserContainer):
        return None
    if node.attr != 'data':
        raise ClassUnsupported(node,f'{shape(owner).record.name}.{node.attr} needs its own retained attribute or bound method adapter',
                               proof='collections wrapper attribute protocol')
    return model.remember(plan,node,data_cell(owner))


def analyze_subscript(model, plan, node, owner, key, environment):
    from .native_classes import ClassUnsupported, shape
    from .native_types import alternatives

    kind = shape(owner)
    if not isinstance(kind, UserContainer):
        return None
    data = kind.record.data
    if kind.record.name == 'UserDict':
        guard_dict_keys(node,data,key)
        return model.mappings.analyze_item(plan,node,data,key,environment)
    index = shape(key)
    if index is None and not model.final:
        return model.cell(plan,node)
    if any(part not in {'int','bool','int_bool'} for part in alternatives(index)):
        raise ClassUnsupported(node,f'{kind.record.name} needs an integer index for this native subscript; slices and custom index conversions are not implemented',
                               proof='typed collections sequence index')
    if kind.record.name == 'UserString':
        return model.cell(plan,node,kind)
    return model.remember(plan,node,data.root().args[0])


def emit_subscript(emitter, node, owner, key, wanted):
    from .native_classes import Expression

    if not isinstance(owner.kind,UserContainer):
        return None
    data = data_value(owner)
    name = owner.kind.record.name
    if name == 'UserDict':
        return emitter.model.mappings.emit_item(emitter,node,data,key,wanted)
    # Sequence reads use the same checked offsets, including negative indices.
    operation = 'class_list_get' if name == 'UserList' else 'class_string_get'
    result = emitter.at(f'{operation}(&({data.code}),&({emitter.number(key)}))',node)
    if name == 'UserString':
        return emitter.encoded(f'Rc::new({owner.kind.record.rust}({result}))',owner.kind,wanted,node)
    return emitter.encoded(result,data.kind.element,wanted,node)


def method_receiver(kind, node, arguments):
    from .native_classes import ClassUnsupported

    if not isinstance(kind, UserContainer):
        return False
    name = kind.record.name
    counts = METHOD_ARITIES.get(name, {}).get(node.func.attr, ())
    if len(node.args) in counts and not node.keywords:
        if name == 'UserDict':
            guard_dict_keys(node,kind.record.data,*arguments[:1])
        return True
    raise ClassUnsupported(node,f'{name}.{node.func.attr} needs a dedicated collections wrapper method adapter',
                           proof='collections wrapper method protocol')


def runtime(model, emitter):
    from .native_classes import shape

    return '\n'.join(f'struct {record.rust}({emitter.rust_type(shape(record.data))});'
                     for record in getattr(model,'user_container_records',{}).values())
