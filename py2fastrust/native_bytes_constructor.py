"""Builtin bytes allocation from typed counts, without source-pattern shortcuts."""


def requires_frames(analysis):
    from .references import BuiltinIdentity
    return any(BuiltinIdentity('bytes')in call.identity.alternatives for facts in analysis.scopes.values()for call in facts.calls.values())


def _integer_items(kind):
    """Lists and tuples whose items are builtin integers (bytes(iterable of ints))."""
    from .native_types import ListType,TupleType,TupleSequenceType
    integral={'int','bool','int_bool'}
    from .native_types import EmptyType
    if isinstance(kind,(ListType,TupleSequenceType)):return kind.element in integral or kind.element is None or isinstance(kind.element,EmptyType)
    return isinstance(kind,TupleType)and all(field in integral for field in kind.fields)


def _slot_sites(model):
    if not hasattr(model,'bytes_slot_sites'):model.bytes_slot_sites={}
    return model.bytes_slot_sites


def _analyze_slot(model,plan,node,value,kind,environment):
    """bytes(obj) calls type(obj).__bytes__(obj) (PyBytes_FromObject via _PyObject_LookupSpecial)."""
    from .native_classes import Environment
    from .native_instance_calls import slot_member
    from .native_aot_callables import analyze_values
    from .call_semantics import Argument,CallArguments
    member=slot_member(model,kind,'__bytes__',node)
    inside=Environment(environment)
    callback=analyze_values(model.callable_cells,plan,node,member.function_cell,CallArguments((Argument(node),),()),[model.cell_for_kind(kind)],[],inside,identity=('bytes_slot',kind))
    model.replace_environment(environment,inside)
    _slot_sites(model)[(plan.index,id(node),kind)]=(member,callback)


def _iterated(model,plan,node,value,environment):
    """bytes(iterable): CPython consumes the iterator (PyBytes_FromObject -> _PyBytes_FromIterator)."""
    from .native_classes import ClassUnsupported,shape,domain,Cell
    from .native_types import alternatives,EmptyType
    from .native_instance_calls import defines_slot
    from .native_class_iterators import iterator_kind
    # _PyBytes_FromIterator asks PyObject_LengthHint(x) after iter(x). Only
    # sources whose hint is unobservable and never negative are implemented.
    if any(defines_slot(model,kind,slot)for kind in alternatives(shape(value))for slot in('__len__','__length_hint__')):
        return False
    for kind in alternatives(shape(value)):
        record=getattr(kind,'record',None)if iterator_kind(kind)else None
        owner=getattr(record,'source',None)
        if owner is not None and isinstance(owner,Cell)and domain(shape(owner))in{'set','frozenset'}:
            return False
    try:
        source=model.iterators.source(plan,node,value,('bytes_constructor',),environment=environment)
    except ClassUnsupported:
        return False
    element=shape(model.iterators.demand(plan,node,model.cell_for_kind(source),environment))
    if element is None and not model.final:
        from .native_guard_flow import AnalysisPending
        raise AnalysisPending()
    for item in alternatives(element):
        if isinstance(item,EmptyType)or item in {'int','bool','int_bool'}:continue
        if getattr(item,'name',None)is not None:
            raise ClassUnsupported(node,"bytes() item needs this source object's __index__ conversion; custom byte numeric conversion is not implemented",types=(('item',element),),proof='bytes item __index__ protocol')
    _slot_sites(model)[(plan.index,id(node),'iterated')]=source
    return True


def _emit_iterated(emitter,node,value,source):
    from .native_classes import Expression
    from .native_unions import project
    from .native_types import EmptyType
    from .native_class_builtins import _type_name
    cursor=emitter.model.iterators.construct(emitter,node,value,kind=source)
    setup,cursor=emitter.capture(cursor)
    pulled=emitter.model.iterators.pull(emitter,node,cursor)
    numbers,item=emitter.fresh(),emitter.fresh()
    def number(kind,code):
        if kind in {'int','bool','int_bool'}:return emitter.number(Expression(code,kind))
        if isinstance(kind,EmptyType):return 'match '+code+'{}'
        return emitter.at('Err::<NativeInt,String>(format!("TypeError: \'{}\' object cannot be interpreted as an integer",'+_type_name(emitter,Expression(code,kind),node)+'))',node)
    converted=project(pulled.kind,item,number)
    loop=setup+'let mut '+numbers+'=Vec::<NativeInt>::new();while let Some('+item+')=('+pulled.code+'){'+numbers+'.push('+converted+');}'
    return '{'+loop+emitter.at('class_bytes_items('+numbers+'.iter())',node)+'}'


def analyze(model,plan,node,arguments,keywords,factory,environment=None):
    from .native_classes import ClassUnsupported,shape
    from .native_instance_calls import defines_slot
    if len(arguments)>1 or keywords:
        raise ClassUnsupported(node,'bytes() text encoding/errors or keyword source binding is not implemented by the native bytes constructor; empty construction and one integral count/bytes source are implemented',proof='native bytes constructor signature/conversion')
    if arguments:
        from .native_types import alternatives,EmptyType
        for kind in alternatives(shape(arguments[0])):
            if getattr(kind,'_native_bytearray',False):continue
            if isinstance(kind,EmptyType)or kind is None or kind in {'int','bool','int_bool','bytes','float','none','str'}:continue
            if _integer_items(kind):continue
            if environment is not None and defines_slot(model,kind,'__bytes__'):
                _analyze_slot(model,plan,node,arguments[0],kind,environment);continue
            if environment is not None and len(alternatives(shape(arguments[0])))==1 and _iterated(model,plan,node,arguments[0],environment):continue
            raise ClassUnsupported(node,'bytes() from this value needs its iterable, __bytes__ or __index__ conversion protocol; those object/iterable forms are not implemented by the native bytes constructor',types=(('source',kind),),proof='native bytes source conversion')
    model.native_bytes_constructor_required=True
    return factory('bytes')


def emit(emitter,node,arguments):
    from .native_classes import Expression
    from .native_unions import union_kind,project
    from .native_class_builtins import _type_name
    if not arguments:return 'Vec::<u8>::new()'
    value=arguments[0]
    if union_kind(value.kind):return project(value.kind,value.code,lambda kind,code:emit(emitter,node,[Expression(code,kind)]))
    from .native_types import EmptyType
    if isinstance(value.kind,EmptyType):return 'native_empty::<Vec<u8>>('+value.code+')'
    if getattr(value.kind,'_native_bytearray',False):return '{let result=('+value.code+').0.borrow().clone();result}'
    if value.kind=='bytes':return '('+value.code+').clone()'
    iterated=_slot_sites(emitter.model).get((emitter.plan.index,id(node),'iterated'))
    if iterated is not None and not _integer_items(value.kind):return _emit_iterated(emitter,node,value,iterated)
    slot=_slot_sites(emitter.model).get((emitter.plan.index,id(node),value.kind))
    if slot is not None:return _emit_slot(emitter,node,value,slot)
    if value.kind in {'int','bool','int_bool'}:return emitter.at('class_bytes_count(&('+emitter.number(value)+'))',node)
    if _integer_items(value.kind):
        from .native_types import ListType,TupleType,EmptyType
        if not isinstance(value.kind,TupleType)and(value.kind.element is None or isinstance(value.kind.element,EmptyType)):
            return '{let _='+value.code+';Vec::<u8>::new()}'
        item=emitter.fresh()
        number=emitter.number(Expression(item+'.clone()',value.kind.element if not isinstance(value.kind,TupleType)else'int'))
        if isinstance(value.kind,TupleType):
            items='['+','.join(emitter.number(Expression('('+value.code+').'+str(index)+'.clone()',field))for index,field in enumerate(value.kind.fields))+']'
            return emitter.at('class_bytes_items('+items+'.iter())',node)
        source='('+value.code+').borrow()'if isinstance(value.kind,ListType)else'('+value.code+').as_slice()'
        result=emitter.fresh()
        return '{let '+result+'='+emitter.at('class_bytes_items('+source+'.iter().map(|'+item+'|'+number+').collect::<Vec<NativeInt>>().iter())',node)+';'+result+'}'
    message='"TypeError: string argument without an encoding".to_owned()'if value.kind=='str'else'format!("TypeError: cannot convert \'{}\' object to bytes",'+_type_name(emitter,value,node)+')'
    return emitter.at('Err::<Vec<u8>,String>('+message+')',node)


def _emit_slot(emitter,node,value,slot):
    from .native_classes import Expression,shape
    from .native_module_linking import ClassReferenceType
    from .native_class_binding_contexts import CapturedClassContext
    from .native_aot_callables import emit_values
    from .native_unions import project,union_kind
    from .native_class_builtins import _type_name
    member,callback=slot
    owner,reference=emitter.fresh(),emitter.fresh()
    setup='let '+owner+'=('+value.code+').clone();let '+reference+'={'+owner+'.borrow().class_definition.clone()};'
    context=Expression(reference,ClassReferenceType(member.owner.index))
    before,function=emitter.capture(emitter.model.class_namespaces.emit_get(emitter,node,context,member))
    outcome=emit_values(emitter,node,callback,function,[Expression(owner+'.clone()',value.kind)],[],shape(callback.result),
                        captured_class_context=CapturedClassContext(member,context))
    held=emitter.fresh()
    def checked(kind,code):
        if kind=='bytes':return '('+code+').clone()'
        name=_type_name(emitter,Expression('('+code+').clone()',kind),node)
        return emitter.at('Err::<Vec<u8>,String>(format!("TypeError: __bytes__ returned non-bytes (type {})",'+name+'))',node)
    result=Expression(held,outcome.kind)
    converted=project(result.kind,result.code,checked)if union_kind(result.kind)else checked(result.kind,result.code)
    return '{'+setup+before+'let '+held+'='+outcome.code+';'+converted+'}'


def runtime(model):
    if not getattr(model,'native_bytes_constructor_required',False):return ''
    number='value.to_i128()'if model.integer=='bigint'else'Some(*value as i128)'
    items='fn class_bytes_items<\'a>(values:impl Iterator<Item=&\'a NativeInt>)->Result<Vec<u8>,String>{let mut bytes=Vec::new();for value in values{let byte='+number.replace('value','value')+'.filter(|byte|*byte>=0&&*byte<256).ok_or_else(||"ValueError: bytes must be in range(0, 256)".to_owned())?;bytes.push(byte as u8);}Ok(bytes)}\n'
    return items+'fn class_bytes_count(value:&NativeInt)->Result<Vec<u8>,String>{let value='+number+'.ok_or_else(||"OverflowError: cannot fit \'int\' into an index-sized integer".to_owned())?;if value<isize::MIN as i128||value>isize::MAX as i128{return Err("OverflowError: cannot fit \'int\' into an index-sized integer".to_owned());}if value<0{return Err("ValueError: negative count".to_owned());}let mut bytes=Vec::new();bytes.try_reserve(value as usize).map_err(|_|"MemoryError".to_owned())?;bytes.resize(value as usize,0);Ok(bytes)}'
