"""Canonical builtin operations shared by direct and captured typed calls.

Explicit arguments arrive already evaluated; no source spelling is substituted
and the adapter never traverses/evaluates argument ASTs a second time.
"""
import ast
from .references import BuiltinIdentity

SUPPORTED=frozenset({"type","exit","quit","classmethod","staticmethod","property","ord","chr","bin","oct","hex","format","repr","ascii","divmod","input","print","int","str","bytes","bytearray","memoryview","bool","float","len","abs","id","globals","locals","isinstance","issubclass",
                     "round","range","list","tuple","sum","min","max","map","zip","enumerate","filter","iter","reversed","next","any","all","pow","sorted","dict","set","frozenset","open"})


def analyze(model,plan,node,identity,arguments,keywords,environment,*,factory=None,call_arguments=None):
    from .native_classes import Cell,ClassUnsupported,merge
    self=model
    cell=(lambda tag=None,args=():model.cell(plan,node,tag,args))if factory is None else factory
    name = identity.name
    if name=='property':
        from .native_properties import analyze_constructor
        return analyze_constructor(model,plan,node,arguments,keywords)
    if name=='type':
        from .native_type_objects import analyze_type
        return analyze_type(model,plan,node,arguments,keywords,cell)
    if name=='bytearray':
        from .native_bytearray import analyze_constructor
        return analyze_constructor(model,plan,node,arguments,keywords,environment,cell)
    if name=='memoryview':
        from .native_memoryview import analyze_constructor
        return analyze_constructor(model,node,arguments,keywords,cell)
    if name=="bytes":
        from .native_bytes_constructor import analyze as analyze_bytes
        return analyze_bytes(model,plan,node,arguments,keywords,cell,environment)
    if name=='slice':
        raise ClassUnsupported(node,'constructing a Python slice object is not implemented; the canonical slice type currently supports native isinstance guards only',proof='native Python slice object carrier')
    if name=='open':
        from .native_open_stdin import analyze_call
        return analyze_call(model,node,cell)
    if name=='round':
        from .native_class_round import analyze as analyze_round
        return analyze_round(model,plan,node,arguments,keywords,factory=cell)
    if name=='sum':
        from .native_sum_binding import bind
        arguments,failure=bind(arguments,keywords,Cell('int'))
        if failure:
            from .native_types import EMPTY
            return cell(EMPTY)
        keywords=[]
    if name in {'exit','quit'}:
        from .native_exit import analyze as analyze_exit
        return analyze_exit(model,plan,node,identity,arguments,keywords,factory=cell)
    if name=='int':
        if len(arguments)==1 and not keywords:
            from .native_index_protocol import guard_unimplemented_source_index
            guard_unimplemented_source_index(model,node,arguments[0],'int()')
        from .native_integer_base import analyze as analyze_integer_base
        explicit=analyze_integer_base(model,plan,node,arguments,keywords,factory=cell)
        if explicit is not None:return explicit
    if name in {"format","repr","ascii"}:
        nonempty_format=(name=='format'and len(arguments)==len(node.args)and len(node.args)>1
                         and not any(isinstance(argument,ast.Starred)for argument in node.args)
                         and isinstance(node.args[1],ast.Constant)
                         and isinstance(node.args[1].value,str)and bool(node.args[1].value))
        if name=='format' and arguments:
            from .native_formatting import analyze_format
            analyze_format(model,plan,node,arguments[0],environment,
                           specification=arguments[1]if len(arguments)>1 else None,nonempty=nonempty_format)
        elif arguments:
            from .native_source_display import analyze as analyze_display
            analyze_display(model,plan,node,arguments[0],environment,name in {'repr','ascii'})
        return cell("str")
    if name in {'ord','chr','bin','oct','hex'}:
        from .native_character_builtins import analyze as analyze_character
        return analyze_character(model,plan,node,name,arguments,keywords,factory=cell)
    if name=='divmod':
        from .native_class_divmod import analyze as analyze_divmod
        return analyze_divmod(model,plan,node,arguments,keywords,factory=cell)
    if name=='tuple':
        from .native_class_materialization import analyze_tuple
        return analyze_tuple(model,plan,node,arguments,keywords,environment,cell)
    if name in {'dict','set','frozenset'}:
        return model.mappings.analyze_builtin(plan,node,name,arguments,keywords,environment,cell)
    if name in {'isinstance','issubclass'} and len(arguments) == 2 and not keywords:
        return cell('bool')
    if name=='sorted':
        from .native_class_sorting import analyze_builtin
        return analyze_builtin(model,plan,node,arguments,keywords,environment,factory=cell)
    if name in {'min','max'}:
        from .native_class_extrema import analyze as analyze_extrema
        return analyze_extrema(model,plan,node,name,arguments,keywords,environment,factory=cell)
    if name=='pow':
        from .native_class_numeric_calls import analyze as analyze_numeric
        return analyze_numeric(model,plan,node,identity,arguments,keywords,environment,factory=cell,call_arguments=call_arguments)
    if name=="globals"and not arguments and not keywords:
        if model.unit is None:
            raise ClassUnsupported(node,"the live module namespace view requires canonical SourceUnit binding ownership metadata",proof="official lexical module bindings")
        model.namespace.globals_observed=True
        return cell("globals_dict")
    if name=="locals"and not arguments and not keywords:
        from .native_function_locals import analyze as analyze_locals
        return analyze_locals(model,plan,node,environment,cell)
    if name == "print":
        if any(key not in {"sep","end","file","flush"} for key,_ in keywords):
            raise ClassUnsupported(node)
        from .native_source_display import analyze as analyze_display
        from .native_classes import shape
        if all(key not in {'sep','end'}or shape(value)in {None,'str','none'}for key,value in keywords):
            for argument in arguments:analyze_display(model,plan,node,argument,environment)
        named=dict(keywords)
        if 'file' in named:
            from .native_print_writers import analyze as analyze_writer
            analyze_writer(model,plan,node,named['file'],'flush' in named,environment)
        return cell("none")
    if name == "input" and not arguments and not keywords:
        from .native_open_stdin import competing_reader
        competing_reader(model)
        return cell("str")
    if name in {"int","str","bool","float"} and len(arguments) <= 1 and not keywords:
        if name=='bool'and arguments:
            from .native_source_lengths import analyze_truth
            analyze_truth(model,plan,node,arguments[0],environment)
        if name=='str'and arguments:
            from .native_source_display import analyze as analyze_display
            analyze_display(model,plan,node,arguments[0],environment)
        if name=='float':
            # float() of an integer is never NaN; the latest (final) pass decides for each call site.
            from .native_classes import shape
            from .native_types import alternatives
            kinds=alternatives(shape(arguments[0]))if arguments else ()
            proofs=getattr(model,'native_integral_floats',None)
            if proofs is None:proofs=model.native_integral_floats={}
            proofs[id(node)]=bool(arguments)and bool(kinds)and all(kind in {'int','bool','int_bool','wide'}for kind in kinds)
        return cell({"int":"int","str":"str","bool":"bool","float":"float"}[name])
    if name == "len" and len(arguments) == 1 and not keywords:
        from .native_source_lengths import analyze_length
        analyze_length(model,plan,node,arguments[0],environment)
        return cell("int")
    if name in {"abs","id"} and len(arguments) == 1 and not keywords:
        if name=='id':
            model.exceptions.observe_identity(plan,node)
            from .native_classes import shape
            from .native_types import alternatives
            if any(getattr(kind,'_native_exception_class',False)for kind in alternatives(shape(arguments[0]))):
                raise ClassUnsupported(node,'id() of a builtin exception class needs a stable class-object address; the typed exception-class carrier preserves class equality and identity predicates but its address protocol is not implemented',proof='stable exception class-object identity address')
        if name=="abs":
            from .native_classes import shape
            from .native_types import alternatives
            if getattr(shape(arguments[0]),'_native_fraction',False):return cell(shape(arguments[0]))
            if set(alternatives(shape(arguments[0])))&{'float','complex'}:
                kinds=[Cell("float")]
                if any(value in {"int","bool","int_bool"}for value in alternatives(shape(arguments[0]))):kinds.append(Cell("int"))
                return cell(kinds[0].tag)if len(kinds)==1 else cell("union",tuple(kinds))
        return cell("int")
    if name == "range" and 1 <= len(arguments) <= 3 and not keywords:
        return cell("range")
    if name=="enumerate":
        from .native_enumerate import analyze as analyze_enumerate
        return analyze_enumerate(model,plan,node,arguments,keywords,environment,factory=cell)
    if name == "filter" and len(arguments)==2 and not keywords:
        result=model.iterators.filter(plan,node,arguments[0],arguments[1],environment)
        return cell(result.root().tag)
    if name in {"map","zip"}and keywords and all(key=="strict"for key,_ in keywords):
        # map/zip evaluate strict with PyObject_IsTrue at construction (source __bool__/__len__).
        from .native_source_lengths import analyze_truth
        for _,value in keywords:analyze_truth(model,plan,node,value,environment)
    if name == "map" and len(arguments)>=2 and all(key=="strict"for key,_ in keywords):
        result=model.iterators.map(plan,node,arguments[0],arguments[1:],environment)
        return cell(result.root().tag)
    if name == "zip" and all(key=="strict"for key,_ in keywords):
        result=model.iterators.zip(plan,node,arguments,environment)
        return cell(result.root().tag)
    if name=='iter' and len(arguments)==2 and not keywords:
        from .native_callable_iterator import analyze
        return analyze(model,plan,node,arguments,factory=cell)
    if name in {"iter","reversed"} and len(arguments)==1 and not keywords:
        from .native_classes import shape
        # A late source kind must not acquire a placeholder cursor ABI.
        if shape(arguments[0]) is None and not model.final:
            return cell()
        if name=='reversed':
            from .native_source_reversal import analyze as source_reverse
            result=source_reverse(model,plan,node,arguments[0],environment)
            if result is not None:return model.remember(plan,node,result)
        cursor=model.iterators.source(plan,node,arguments[0],operation="reverse"if name=="reversed"else"source",environment=environment)
        from .native_finite_cursors import members
        if members(model.iterators,cursor):
            value=model.cell_for_kind(cursor)
            return cell(value.tag,value.args)
        return cell(cursor)
    if name == "next" and 1<=len(arguments)<=2 and not keywords:
        model.exceptions.require(node)
        from .native_class_iterators import iterator_kind
        from .native_types import alternatives
        from .native_classes import shape,Environment
        result=cell()
        from .native_stdin_iteration import analyze_next as stdin_next
        line=stdin_next(model,plan,node,arguments[0])
        if line is not None:
            model.contribute(result,line,node)
            if len(arguments)==2:model.contribute(result,arguments[1],node)
            return result
        from .native_source_iteration import analyze_next
        direct=analyze_next(model.iterators,plan,node,arguments[0],environment)
        if direct is not None:
            model.contribute(result,direct,node)
            if len(arguments)==2:model.contribute(result,arguments[1],node)
            return result
        kinds=alternatives(shape(arguments[0]))
        valid=[kind for kind in kinds if iterator_kind(kind)or getattr(kind,'_native_class_generator',False)]
        if len(valid)==len(kinds):
            model.contribute(result,model.iterators.demand(plan,node,arguments[0],environment),node)
        elif valid:
            branches=[Environment(environment)]
            for kind in valid:
                inside=Environment(environment)
                model.contribute(result,model.iterators.demand(plan,node,model.cell_for_kind(kind),inside),node)
                branches.append(inside)
            joined=branches[0]
            for branch in branches[1:]:joined=model.join(joined,branch,node,'next_iterator_union')
            model.replace_environment(environment,joined)
        elif shape(arguments[0])is not None:model.contribute(result,Cell("none"),node)
        if len(arguments)==2:model.contribute(result,arguments[1],node)
        return result
    if name in {"any","all"}and len(arguments)==1 and not keywords:
        from .native_classes import shape
        from .native_class_iterators import iterator_kind
        source=arguments[0]
        if not iterator_kind(shape(source))and not getattr(shape(source),'_native_class_generator',False):
            source=Cell(model.iterators.source(plan,node,source,environment=environment))
        item=model.iterators.demand(plan,node,source,environment)
        # Each item's truth may call a source __bool__/__len__.
        from .native_source_lengths import analyze_truth
        analyze_truth(model,plan,node,item,environment,identity=('any_all',))
        return cell("bool")
    if name == "list" and len(arguments) <= 1 and not keywords:
        result = cell("list",(Cell(),))
        if arguments:
            from .native_class_materialization import list_source
            original=arguments[0]
            arguments=[list_source(model,plan,node,original,environment)]
            from .native_source_lengths import analyze_hint
            analyze_hint(model,plan,node,original,environment,'list')
            self.contribute(result.root().args[0],self.iterators.demand(plan,node,arguments[0],environment),node)
        return result
    if name == "sum" and 1 <= len(arguments) <= 2 and not keywords:
        from .native_types import EmptyType
        source=arguments[0]
        from .native_classes import shape
        from .native_integer_mapping_folds import element as mapping_element
        item = mapping_element(model,node,source)
        if item is None:
            if self.iterators.needs_source_cursor(shape(source)):source=Cell(self.iterators.source(plan,node,source,environment=environment))
            item = self.iterators.demand(plan,node,source,environment)
        item = item.root()
        from .native_types import alternatives as _alternatives
        from .native_float_sum import analyze as analyze_float_sum
        item_kind=shape(item)
        item_kinds=() if item_kind is None or isinstance(item_kind,EmptyType) else _alternatives(item_kind)
        floating_sum=analyze_float_sum(model,node,item_kinds,arguments[1]if len(arguments)==2 else Cell("int"),cell)
        if floating_sum is not None:return floating_sum
        if len(arguments)==2 and arguments[1].root().tag in {"list","tuple","tuple_sequence"}:
            # PyNumber_Add(result, item) per element: each step builds a new list;
            # with no elements the start object itself is the result.
            result=cell()
            self.contribute(result,arguments[1],node)
            from .native_types import ListType,TupleType,TupleSequenceType,alternatives as _kinds
            if not isinstance(item.tag,EmptyType)and item.tag is not None:
                kinds=_kinds(shape(item))
                sequences=(ListType,TupleType,TupleSequenceType)if arguments[1].root().tag=="list"else(TupleType,TupleSequenceType)
                if all(kind in {"int","bool","int_bool","float","none","str"}for kind in kinds):pass
                elif all(isinstance(kind,sequences)and not getattr(kind,'_native_named_tuple',False)for kind in kinds):
                    self.contribute(result,self.binary(plan,node,ast.Add(),result,item,identity=("sum_sequence_add",)),node)
                else:
                    raise ClassUnsupported(node,'summing these items onto a list or tuple start needs their reflected __radd__ protocol; same-family sequence and builtin scalar items are implemented',
                                           types=(('item',shape(item)),),proof='sum sequence item addition protocol')
            return result
        from .native_fractions import FRACTION,RATIONALS
        if (FRACTION in _alternatives(shape(item))and all(kind in RATIONALS for kind in _alternatives(shape(item)))
                and(len(arguments)==1 or shape(arguments[1])in{"int","bool","int_bool"})):
            # PyNumber_Add(total, item) per element: the int start becomes a Fraction at the first Fraction item.
            result=cell()
            self.contribute(result,arguments[1]if len(arguments)==2 else Cell("int"),node)
            self.contribute(result,self.binary(plan,node,ast.Add(),result,item,identity=("sum_rational_add",)),node)
            return result
        optional_items=[kind for kind in _alternatives(shape(item))if not isinstance(kind,EmptyType)]
        if 'none'in optional_items and all(kind in{"int","bool","int_bool","none"}for kind in optional_items):
            # int + None raises TypeError at the first None item; the total stays an int.
            model.exceptions.require(node)
            start=arguments[1]if len(arguments)==2 else Cell("int")
            if start.root().tag in {None,"int","bool","int_bool"}:return cell("int")
        if not isinstance(item.tag,EmptyType)and item.tag not in {None,"int","bool","int_bool"}and not(
                'none'in optional_items and all(kind in{"int","bool","int_bool","none"}for kind in optional_items)):
            from .native_types import alternatives
            if 'float'in alternatives(shape(item)):
                raise ClassUnsupported(node,'sum of floating values needs its retained float addition and initial-accumulator identity protocol; that typed reducer is not implemented',proof='floating sum addition and result identity')
            raise ClassUnsupported(node)
        start=arguments[1]if len(arguments)==2 else Cell("int")
        if start.root().tag not in {None,"int","bool","int_bool"}:
            raise ClassUnsupported(node,"this sum start needs its numeric/container addition and initial-value identity protocol; only builtin integer and boolean starts are currently represented",proof="sum start and addition result representation")
        result=cell()
        self.contribute(result,start,node)
        if not isinstance(item.tag,EmptyType):self.contribute(result,Cell("int"),node)
        return result
    if name in {"min","max"} and arguments and not keywords:
        result = cell()
        for value in arguments if len(arguments)>1 else [self.iterators.demand(plan,node,arguments[0],environment)]:
            merge(result,value,node)
        return result
    return None


def emit(emitter,node,identity,arguments,keywords,wanted,raw_kind,*,owned_list=False,length_hint=None):
    from .native_classes import Expression
    from .native_float_identity import enabled as float_identity_enabled,floating
    if float_identity_enabled(emitter.model)and(
            identity.name in {'pow','divmod','round'}and(any(floating(value.kind)for value in arguments)or floating(wanted))
            or identity.name=='format'and arguments and floating(arguments[0].kind)):
        power_allowed=False
        if identity.name=='pow':
            from .native_integral_powers import retained_call_supported
            from .native_float_powers import retained_real_call
            power_allowed=retained_call_supported(arguments,keywords)or retained_real_call(arguments,keywords)
        if identity.name in {'round','divmod'}:
            # round and divmod read the float values and return ints or new float objects.
            from .native_types import alternatives as choices
            power_allowed=bool(arguments)and all(kind in {'float','int','bool','int_bool'}for value in arguments for kind in choices(value.kind))
        if not power_allowed:
            from .native_classes import ClassUnsupported
            raise ClassUnsupported(node,identity.name+' needs its retained float producer/observer adapter in identity-sensitive containers; that adapter is not implemented',proof='typed float producer and observer contract')
    from .native_unions import project,union_kind
    from .native_builtin_singletons import has_singleton
    if identity.name=='property':
        from .native_properties import emit_constructor
        return emit_constructor(emitter,node,arguments,keywords,wanted)
    if identity.name=='locals':
        from .native_function_locals import emit as emit_locals
        return emit_locals(emitter,node,wanted,raw_kind)
    if identity.name=='open':
        return Expression(emitter.coerce(Expression('()','stdin_file'),wanted,node),wanted)
    if identity.name=='round':
        from .native_class_round import emit as emit_round
        return emit_round(emitter,node,arguments,keywords,wanted)
    if identity.name=='sum':
        from .native_sum_binding import bind
        arguments,failure=bind(arguments,list(keywords.items()),Expression(emitter.literal(0),'int',0))
        if failure:
            from .native import _string
            return _error(emitter,node,wanted,_string(failure)+'.to_owned()')
        keywords={}
    if identity.name in {'exit','quit'}:
        from .native_exit import emit as emit_exit
        return emit_exit(emitter,node,identity,arguments,list(keywords.items()),wanted)
    if identity.name=="print"and "flush"in keywords and has_singleton(keywords["flush"].kind):
        checked=emitter.fresh()
        converted=emitter.truth(keywords["flush"],node)
        result=emit(emitter,node,identity,arguments,{**keywords,"flush":Expression(checked,"bool")},wanted,raw_kind)
        return Expression("{let "+checked+"="+converted+";"+result.code+"}",result.kind)
    if identity.name=='int':
        from .native_integer_base import emit as emit_integer_base
        explicit=emit_integer_base(emitter,node,arguments,keywords,wanted)
        if explicit is not None:return explicit
    if identity.name in {'ord','chr','bin','oct','hex'}:
        from .native_character_builtins import emit as emit_character
        return emit_character(emitter,node,identity.name,arguments,keywords,wanted)
    if identity.name in {"format","repr","ascii"}:
        from .native_formatting import emit_builtin
        return emit_builtin(emitter,node,identity.name,arguments,keywords,wanted)
    if identity.name in {'min','max'}:
        from .native_class_extrema import emit as emit_extrema
        return emit_extrema(emitter,node,identity.name,arguments,keywords,wanted)
    if identity.name=='tuple':
        from .native_class_materialization import emit_tuple
        return emit_tuple(emitter,node,arguments,wanted)
    if identity.name in {'dict','set','frozenset'}:
        return emitter.model.mappings.emit_builtin(emitter,node,identity.name,arguments,keywords,wanted)
    if identity.name=='sorted':
        from .native_class_sorting import emit_builtin
        return emit_builtin(emitter,node,arguments,keywords,wanted)
    if arguments and getattr(arguments[0].kind,'_native_class_generator',False):
        from .native_immediate_generators import CONSUMERS
        if identity.name in CONSUMERS:return emitter.model.generators.consume(emitter,node,identity.name,arguments[0],arguments,keywords,wanted)
    if identity.name=='type':
        from .native_type_objects import emit_type
        return emit_type(emitter,node,arguments,keywords,wanted)
    if identity.name == 'isinstance':
        from .native_type_checks import emit as emit_type_check
        return emit_type_check(emitter,node,arguments)
    if identity.name == 'issubclass':
        from .native_type_checks import emit_subclass
        return emit_subclass(emitter,node,arguments)
    if identity.name=='divmod':
        from .native_class_divmod import emit as emit_divmod
        return emit_divmod(emitter,node,arguments,keywords,wanted)
    if identity.name=='pow':
        from .native_class_numeric_calls import emit as emit_numeric
        return emit_numeric(emitter,node,identity,arguments,keywords,wanted)
    # Inspect finite tagged alternatives over captured values. Arguments and
    # keyword expressions have already run; these matches never replay them.
    from .native_finite_cursors import members as finite_cursors
    finite_id=(identity.name=='id'and arguments and finite_cursors(emitter.model.iterators,arguments[0].kind))
    if (identity.name in {"len","abs","int","bool","float","list","sum","next"}or finite_id)and arguments and union_kind(arguments[0].kind):
        value=arguments[0]
        code=project(value.kind,value.code,lambda kind,code:emit(emitter,node,identity,
            [Expression(f"({code}).clone()",kind)]+arguments[1:],keywords,wanted,raw_kind).code)
        return Expression(code,wanted)
    if identity.name=="print":
        for key in ("sep","end","file"):
            value=keywords.get(key)
            if value is not None and union_kind(value.kind):
                code=project(value.kind,value.code,lambda kind,code:emit(emitter,node,identity,arguments,
                    {**keywords,key:Expression(f"({code}).clone()",kind)},wanted,raw_kind).code)
                return Expression(code,wanted)
    return _emit(emitter,node,identity,arguments,keywords,wanted,raw_kind,owned_list=owned_list)


def _sum_optional(emitter,node,total,item,wanted):
    """total + item for an int-or-None item (int.__add__ then NoneType has no __radd__)."""
    from .native_unions import project
    from .native_classes import Expression
    def branch(kind,code):
        if kind=='none':
            return emitter.at(f'Err::<{emitter.rust_type(wanted)},String>("TypeError: unsupported operand type(s) for +: \'int\' and \'NoneType\'".to_owned())',node)
        value=emitter.numeric.binary(ast.Add(),emitter.scalar(total),emitter.scalar(Expression('('+code+').clone()',kind)),node)
        return emitter.coerce(value,wanted,node)
    return project(item.kind,item.code,branch)


def _kinds_of(kind):
    from .native_types import alternatives
    return alternatives(kind)


def _type_name(emitter,value,node):
    from .native_classes import domain
    from .native import _string
    from .native_module_linking import ClassReferenceType,ModuleType
    from .native_types import EmptyType
    # An operand that always raises never reaches the type-name observer.
    if isinstance(value.kind,EmptyType):return 'native_empty::<&str>('+value.code+')'
    if isinstance(value.kind,ClassReferenceType):return '"type"'
    if isinstance(value.kind,ModuleType):return '"module"'
    if getattr(value.kind,'_native_exception_value',False):return f'({value.code}).payload.class_name()'
    if hasattr(value.kind,'_native_python_type_name'):return _string(value.kind._native_python_type_name)
    if getattr(value.kind,'_native_builtin_singleton',False):return _string(value.kind.type_name)
    tag=domain(value.kind)
    if tag=='wide':return '"int"'
    if tag=='cmp_key':return '"functools.KeyWrapper"'
    if tag=="int_bool":return f'match {value.code}{{NativeScalar::Int(_)=>"int",NativeScalar::Bool(_)=>"bool"}}'
    if tag=="object":return _string(emitter.model.classes[value.kind.name].node.name)
    if tag=="globals_dict":return '"dict"'
    if getattr(value.kind,'_native_class_deque',False):return '"collections.deque"'
    if getattr(value.kind,'_native_class_mapping',False)and value.kind.record.flavor in {'Counter','defaultdict','OrderedDict'}:
        return _string('collections.'+value.kind.record.flavor if value.kind.record.flavor!='Counter'else'Counter')
    if tag=="iterator"and hasattr(value.kind.record,"tool"):return _string("itertools."+value.kind.record.tool)
    if tag=="iterator"and value.kind.record.operation in {"filter","map","zip","enumerate"}:
        return _string(value.kind.record.operation)
    if tag=='iterator' and value.kind.record.operation=='callable_iterator':return '"callable_iterator"'
    if tag=="iterator"and value.kind.record.operation in {'source_generator','retained_generator_expression'}:return '"generator"'
    if tag=="iterator"and value.kind.record.operation in {'bytearray_source','bytearray_reverse'}:
        return _string('bytearray_iterator'if value.kind.record.operation=='bytearray_source'else'reversed')
    if tag=="iterator"and value.kind.record.operation=='source':
        from .native_classes import shape
        source=domain(shape(value.kind.record.source))
        if source in {'list','tuple','tuple_sequence','bytes'}:
            return _string({'list':'list_iterator','tuple':'tuple_iterator','tuple_sequence':'tuple_iterator','bytes':'bytes_iterator'}[source])
    if tag=="iterator"and value.kind.record.operation=='source_reverse_sequence':return '"reversed"'
    if tag=="iterator"and value.kind.record.operation=='reverse':
        from .native_classes import shape
        source=domain(shape(value.kind.record.source))
        if source in {'list','tuple','tuple_sequence','str','bytes'}:
            return _string('list_reverseiterator'if source=='list'else'reversed')
    if tag=="tuple_sequence":return '"tuple"'
    if tag=='dict_view':return _string('dict_'+value.kind.record.mode)
    if tag=="function":
        from .native_callable_carriers import dispatch
        from .native_bound_methods import BoundMethodTarget
        from .references import BuiltinIdentity
        from .native_type_checks import TYPE_NAMES
        def name(target,payload):
            if isinstance(target,int):return '"function"'
            if isinstance(target,BoundMethodTarget):return '"method"'
            if isinstance(target,BuiltinIdentity):
                return _string('Quitter'if target.name in {'exit','quit'}else'type'if target.name in TYPE_NAMES else'builtin_function_or_method')
            adapter=emitter.model.callable_cells.member_adapters.get(target.module)
            if adapter is not None and hasattr(adapter,'member_type_name'):return _string(adapter.member_type_name(target.name))
            return _string('type'if adapter is not None and target.name in getattr(adapter,'TYPES',())else'builtin_function_or_method')
        return dispatch(emitter,value.kind,value.code,name,borrow=True)
    return _string({"none":"NoneType"}.get(tag,tag))


def _error(emitter,node,kind,message):
    from .native_classes import Expression
    return Expression(emitter.at(f'Err::<{emitter.rust_type(kind)},String>({message})',node),kind)


def _emit(emitter,node,identity,arguments,keywords,wanted,raw_kind,*,owned_list=False,length_hint=None):
    from .native import _Expression
    from .native_classes import Expression,ClassUnsupported,domain
    from .native_types import ListType
    self=emitter
    name=identity.name
    from .native_source_iteration import has_protocol
    if name in {'list','sum','min','max','any','all'}and arguments and has_protocol(self.model,arguments[0].kind):
        original=arguments[0]
        if name=='list':
            setup,original=self.capture(Expression('('+original.code+').clone()',original.kind))
            before,source=self.capture(self.model.iterators.construct(self,node,Expression('('+original.code+').clone()',original.kind)));setup+=before
            from .native_source_lengths import emit_hint
            hint=emit_hint(self,node,original,'list')
            if hint is not None:
                saved=self.fresh();setup+='let '+saved+'='+hint+';';hint=saved
        else:
            setup,source=self.capture(self.model.iterators.construct(self,node,original));hint=None
        result=_emit(self,node,identity,[source]+arguments[1:],keywords,wanted,raw_kind,owned_list=owned_list,length_hint=hint)
        return Expression('{'+setup+result.code+'}',result.kind)
    if name=="enumerate":
        from .native_enumerate import emit as emit_enumerate
        return emit_enumerate(emitter,node,arguments,keywords,wanted)
    code=None
    if name=='bytearray':
        from .native_bytearray import emit_constructor
        return emit_constructor(self,node,arguments,keywords)
    if name=='memoryview':
        from .native_memoryview import emit_constructor
        return emit_constructor(self,node,arguments,keywords,wanted)
    if name=="bytes":
        from .native_bytes_constructor import emit as emit_bytes
        return Expression(emit_bytes(self,node,arguments),wanted)
    if name=="globals":code="ClassGlobalsView(class_scope.globals.clone())"
    elif name in {"input","reader_text","reader_bytes","read_text","read_bytes"}:
        if name in {"reader_bytes","read_bytes"}:
            code = self.at(f"class_read_bytes(&class_scope,{str(name=='reader_bytes').lower()})",node)
        else:
            code = self.at(f"class_read_text(&class_scope,{str(name!='read_text').lower()},{str(name=='input').lower()})",node)
    elif name == "print":
        sep = keywords.get("sep",Expression('" "','str',' '))
        end = keywords.get("end",Expression('"\\n"','str','\n'))
        if sep.kind == 'none':
            sep = Expression('" "','str',' ')
        if end.kind == 'none':
            end = Expression('"\\n"','str','\n')
        for key,value in (("sep",sep),("end",end)):
            if value.kind!='str':
                name=_type_name(emitter,value,node)
                return _error(emitter,node,wanted,f'format!("TypeError: {key} must be None or a string, not {{}}",{name})')
        stream=keywords["file"].kind if "file"in keywords else "none"
        from .native_print_writers import writer_kind
        if writer_kind(stream):
            from .native_print_writers import emit as emit_writer
            given=lambda key:keywords[key]if key in keywords and keywords[key].kind!='none'else None
            code=emit_writer(self,node,keywords["file"],arguments,given("sep"),given("end"),keywords.get("flush"))
            return self.encoded("{"+code+"()}","none",wanted,node)
        if stream not in {"none","stdout","stderr"}:
            raise ClassUnsupported(node,"this print file needs the supplied writer object's write/flush protocol; typed arbitrary output writers are not implemented",proof="print file writer protocol")
        from .native_stdout import append as write_stdout
        def append(text, literal=None):
            return write_stdout(self, node, text, output='class_scope.io.borrow_mut().output', literal=literal, stdout=stream!='stderr')
        pieces=[]
        for i,value in enumerate(arguments):
            if i:
                pieces.append(append(f'&{sep.code}', sep.constant))
            binary_stdout=getattr(self.model,'native_binary_stdout',False) and stream!='stderr'
            if value.kind=='int' and self.model.integer!='bigint' and not binary_stdout:
                captured=self.fresh()
                pieces.append('{'+f'let {captured}={value.code};use std::fmt::Write as _;'
                    f'write!(&mut class_scope.io.borrow_mut().output,"{{}}",{captured}).expect("String formatting failed");'+'}')
            elif value.kind in {'str','bool','none'}:
                captured=self.fresh()
                text=(f'&({captured})' if value.kind=='str' else
                      f'if {captured}{{"True"}}else{{"False"}}' if value.kind=='bool' else '"None"')
                binding=f'let _={value.code};' if value.kind=='none' else f'let {captured}={value.code};'
                written = append(text, value.constant) if value.kind == 'str' or binary_stdout else f'class_scope.io.borrow_mut().output.push_str({text});'
                pieces.append('{'+binding+written+'}')
            else:
                rendered=self.fresh()
                pieces.append(f"let {rendered}={self.show(value,node)};" + append(f'&{rendered}'))
        pieces.append(append(f'&{end.code}', end.constant))
        if stream=="stderr":
            # Each piece is written to the line-buffered error stream as soon as
            # it is rendered, so output of nested str() calls interleaves as in
            # CPython and a failing conversion leaves earlier pieces written.
            buffer=self.fresh()
            pieces=["{"+f"let mut {buffer}=String::new();"+piece.replace("class_scope.io.borrow_mut().output",buffer)
                    +f"class_stderr_write(&class_scope,&{buffer});"+"}"for piece in pieces]
            code="{"+"".join(pieces)+"()}"
            raw_kind="none"
            return self.encoded(code,raw_kind,wanted,node)
        if "flush"in keywords:
            flush = self.truth(keywords["flush"])
            call = self.at("native_flush_output(&mut class_scope.io.borrow_mut().output)",node)
            pieces.append(f"if {flush}{{{call};}}")
        code = "{"+"".join(pieces)+"()}"
    elif name == "len":
        from .native_user_containers import data_value
        value=data_value(arguments[0])
        from .native_source_lengths import emit_length
        source_length=emit_length(self,node,value)
        if source_length is not None:return source_length
        from .native_self_containers import SelfContainer,length as recursive_length
        if isinstance(value.kind,SelfContainer):length=recursive_length(value)
        elif domain(value.kind)in {'array','bytearray'}:length=value.code+'.0.borrow().len()'
        elif domain(value.kind)=='memoryview':
            from .native_memoryview import length as view_length
            length=view_length(self,node,value)
        elif domain(value.kind)=='dict_view':length=self.model.mappings.views.length(self,value)
        elif domain(value.kind)in {"list","dict","set","deque"}:length=f"{value.code}.borrow().len()"
        elif domain(value.kind)=="str":
            length=f"{value.code}."+("len()"if self.model.string_mode=="ascii"else"codepoint_len()")
        elif domain(value.kind)in {"bytes","tuple_sequence"}:length=f"{value.code}.len()"
        elif domain(value.kind)=="tuple":length=str(len(value.kind.fields))
        elif domain(value.kind)=="globals_dict":length=f"class_globals_length(&{value.code})"
        elif domain(value.kind)=="range":
            from .native_range_protocols import length as range_length
            length=range_length(self,node,value)
        else:
            name=_type_name(emitter,value,node)
            return _error(emitter,node,wanted,f'format!("TypeError: object of type \'{{}}\' has no len()",{name})')
        code=f"class_from_usize({length})"
        raw_kind='int'
    elif name == "int":
        raw_kind='int'
        if not arguments:code=self.literal(0)
        elif getattr(arguments[0].kind,'_native_fraction',False):
            from .native_fractions import trunc
            code=trunc(self,arguments[0])
        elif getattr(arguments[0].kind,'_native_int_enum_member',False):code=self.number(arguments[0])
        elif domain(arguments[0].kind) in {"int","bool","int_bool"}:code=self.number(arguments[0])
        elif arguments[0].kind=='str':code=self.at(f"class_parse_text(&{arguments[0].code})",node)
        elif arguments[0].kind=='bytes':code=self.at(f"class_parse_bytes(&{arguments[0].code})",node)
        elif getattr(arguments[0].kind,'_native_bytearray',False):
            data=self.fresh();code='{let '+data+'='+arguments[0].code+'.0.borrow().clone();'+self.at('class_parse_bytes(&'+data+')',node)+'}'
        elif arguments[0].kind=='float':
            operation="Int::from_f64"if self.model.integer=="bigint"else"native_float_integer"
            code=self.at(f"{operation}({self.scalar(arguments[0]).code})",node)
        else:
            name=_type_name(emitter,arguments[0],node)
            return _error(emitter,node,wanted,f'format!("TypeError: int() argument must be a string, a bytes-like object or a real number, not \'{{}}\'",{name})')
    elif name == "str":
        if arguments and arguments[0].kind=="int"and self.model.integer!="bigint":
            # Fixed-width digits go straight into (usually inline) text.
            return self.encoded(f"native_int_text({arguments[0].code})","str",wanted,node)
        code=('NativeText::new()'if not arguments else arguments[0].code+'.clone()'
              if arguments[0].kind=="str"else self.show(arguments[0],node))
    elif name == "bool":
        code='false'if not arguments else self.truth(arguments[0],node)
        raw_kind='bool'
    elif name == "float":
        from .native_float_constructor import frame_value
        code="0.0_f64"if not arguments else frame_value(self,arguments[0],node)
        if not arguments or arguments[0].kind!='float':
            from .native_float_identity import wrap as wrap_float_identity
            code=wrap_float_identity(self,code,node)
    elif name == "abs":
        value=arguments[0]
        if getattr(value.kind,'_native_fraction',False):
            return self.encoded(f'Rc::new(({value.code}).absolute())',value.kind,wanted,node)
        from .native_complex_literals import absolute as complex_absolute
        complex_value=complex_absolute(self,value,node,wanted)
        if complex_value is not None:return complex_value
        if domain(value.kind)in{"int","bool","int_bool"}:
            number=self.number(value)
            code=f"({number}).abs()"if self.model.integer=="bigint"else f"({number}).wrapping_abs()"
            raw_kind='int'
        elif value.kind=="float":
            from .native_float_identity import wrap as wrap_float_identity
            code=wrap_float_identity(self,f"({self.scalar(value).code}).abs()",node);raw_kind="float"
        else:
            name=_type_name(emitter,value,node)
            return _error(emitter,node,wanted,f'format!("TypeError: bad operand type for abs(): \'{{}}\'",{name})')
    elif name == "id":
        if getattr(arguments[0].kind,'_native_builtin_type',False):
            raise ClassUnsupported(node,'id() of a builtin class needs a stable runtime class-object address; the native class carrier preserves equality and is, but its address observer is not implemented',types=(('class',arguments[0].kind),),proof='stable builtin class-object address')
        if domain(arguments[0].kind)in {'array','bytearray'}:
            return Expression('class_from_usize(Rc::as_ptr(&'+arguments[0].code+'.0)as usize)',wanted)
        if domain(arguments[0].kind)not in{"exception_value","object","list","iterator","dict","set","dict_view"}:raise ClassUnsupported(node)
        from .native_value_classes import identity
        code=f"class_from_usize({identity(emitter.model,arguments[0].kind,arguments[0].code)})"
        raw_kind='int'
    elif name == "range":
        before=''
        if any(value.kind not in {'int','bool','int_bool'}for value in arguments):
            from .native_index_protocol import frame as index_value
            captured=[]
            for value in arguments:
                setup,value=self.capture(value);before+=setup;captured.append(value)
            values=[index_value(self,value,node)for value in captured]
        else:values=[self.number(value)for value in arguments]
        if len(values)==1:values.insert(0,self.literal(0))
        if len(values)==2:values.append(self.literal(1))
        code=self.at("class_range("+",".join(values)+")",node)
        if before:code='{'+before+code+'}'
    elif name == "filter":
        return self.model.iterators.emit_filter(self,node,arguments[0],arguments[1],wanted)
    elif name == "map":
        return self.model.iterators.emit_map(self,node,arguments[0],arguments[1:],keywords.get("strict",Expression("false","bool",False)),wanted)
    elif name == "zip":
        return self.model.iterators.emit_multiple(self,node,arguments,keywords.get("strict",Expression("false","bool",False)),wanted)
    elif name=='iter' and len(arguments)==2:
        from .native_callable_iterator import emit
        return emit(emitter,node,arguments,wanted)
    elif name in {"iter","reversed"}:
        if name=='reversed':
            from .native_source_reversal import emit as source_reverse
            result=source_reverse(self,node,arguments[0],wanted)
            if result is not None:return result
        return self.model.iterators.construct(self,node,arguments[0],kind=wanted)
    elif name == "next":
        from .native_class_iterators import iterator_kind
        from .native_stdin_iteration import emit_next as stdin_next
        line=stdin_next(self,node,arguments,wanted)
        if line is not None:return line
        from .native_source_iteration import emit_next
        direct=emit_next(self.model.iterators,self,node,arguments,wanted)
        if direct is not None:return direct
        if not iterator_kind(arguments[0].kind):
            actual=_type_name(self,arguments[0],node)
            return _error(self,node,wanted,f'format!("TypeError: \'{{}}\' object is not an iterator",{actual})')
        pulled=self.model.iterators.pull(self,node,arguments[0],stop='clear'if len(arguments)==2 else'propagate');current=self.fresh()
        present=self.coerce(Expression(current,pulled.kind),wanted,node)
        from .native_exception_values import stop_iteration
        absent=self.coerce(arguments[1],wanted,node)if len(arguments)==2 else stop_iteration(self,node,wanted)
        return Expression(f"match {pulled.code}{{Some({current})=>{present},None=>{absent}}}",wanted)
    elif name in {"any","all"}:
        from .native_class_iterators import iterator_kind
        source=arguments[0];setup=""
        if not iterator_kind(source.kind):
            setup,source=self.capture(self.model.iterators.construct(self,node,source))
        pulled=self.model.iterators.pull(self,node,source);current=self.fresh();test=self.truth(Expression(current,pulled.kind),node,identity=('any_all',))
        if name=="all":test="!("+test+")"
        return Expression("{"+setup+"loop{"+f"let Some({current})=({pulled.code}) else{{break {str(name=='all').lower()};}};if {test}{{break {str(name=='any').lower()};}}"+"}}","bool")
    elif name == "list":
        from .native_unobserved_set_order import selected as unobserved_set
        def wrap(values):return values if owned_list else f'class_list({values})'
        if not arguments:code=wrap(f"Vec::<{self.rust_type(wanted.element)}>::new()")
        elif unobserved_set(self.model,self.plan,node,arguments[0].kind):
            from .native_unobserved_set_order import construct
            before,source=self.capture(construct(self,node,arguments[0]))
            pulled=self.model.iterators.pull(self,node,source);current=self.fresh();values=self.fresh()
            item=self.coerce(Expression(current,pulled.kind),wanted.element,node)
            code="{"+before+f"let mut {values}=Vec::<{self.rust_type(wanted.element)}>::new();loop{{let Some({current})=({pulled.code}) else{{break;}};{values}.push({item});}}"+wrap(values)+"}"
        elif self.model.mappings.views.element(arguments[0].kind)is not None:
            before,source=self.capture(self.model.iterators.construct(self,node,arguments[0]))
            pulled=self.model.iterators.pull(self,node,source);current=self.fresh();values=self.fresh()
            item=self.coerce(Expression(current,pulled.kind),wanted.element,node)
            code="{"+before+f"let mut {values}=Vec::<{self.rust_type(wanted.element)}>::new();loop{{let Some({current})=({pulled.code}) else{{break;}};{values}.push({item});}}"+wrap(values)+"}"
        elif domain(arguments[0].kind)=="iterator":
            pulled=self.model.iterators.pull(self,node,arguments[0]);current=self.fresh();values=self.fresh()
            item=self.coerce(Expression(current,pulled.kind),wanted.element,node)
            from .native_source_lengths import reserve_hint
            if length_hint is None:
                from .native_materializer_hints import emit as materializer_hint
                length_hint=materializer_hint(self,node,arguments[0],'list')
            reserve=reserve_hint(self,node,values,length_hint)
            code="{"+f"let mut {values}=Vec::<{self.rust_type(wanted.element)}>::new();"+reserve+f"loop{{let Some({current})=({pulled.code}) else{{break;}};{values}.push({item});}}"+wrap(values)+"}"
        elif domain(arguments[0].kind)=="list":
            source=arguments[0]
            if source.kind.element==wanted.element:code=wrap(f"{source.code}.borrow().clone()")
            else:
                item=self.fresh()
                converted=self.coerce(Expression(item+".clone()",source.kind.element),wanted.element,node)
                code=wrap(f"{source.code}.borrow().iter().map(|{item}|{converted}).collect::<Vec<{self.rust_type(wanted.element)}>>()")
        elif domain(arguments[0].kind)=="tuple_sequence":
            source=arguments[0];item=self.fresh()
            converted=self.coerce(Expression(item+".clone()",source.kind.element),wanted.element,node)
            code=wrap(f"{source.code}.iter().map(|{item}|{converted}).collect::<Vec<{self.rust_type(wanted.element)}>>()")
        elif domain(arguments[0].kind)=="range":
            values=f"{arguments[0].code}.iter()"
            if wanted.element!='int':
                item=self.fresh()
                converted=self.coerce(Expression(item,'int'),wanted.element,node)
                values+=f".map(|{item}|{converted})"
            from .native_materializer_hints import emit as materializer_hint
            from .native_source_lengths import reserve_hint
            retained=self.fresh()
            hint=materializer_hint(self,node,arguments[0],'list')
            reserve=reserve_hint(self,node,retained,hint)
            code='{'+f'let mut {retained}=Vec::<{self.rust_type(wanted.element)}>::new();'+reserve+retained+'.extend('+values+');'+wrap(retained)+'}'
        elif domain(arguments[0].kind)=="tuple":
            value=arguments[0]
            elements=[self.coerce(Expression(f"{value.code}.{i}.clone()",kind),wanted.element,node)for i,kind in enumerate(value.kind.fields)]
            code=wrap("vec!["+",".join(elements)+"]")
        elif domain(arguments[0].kind)in {"none","int","bool","int_bool","float","function"}:
            name=_type_name(self,arguments[0],node)
            return _error(self,node,wanted,f'format!("TypeError: \'{{}}\' object is not iterable",{name})')
        else:
            before,source=self.capture(self.model.iterators.construct(self,node,arguments[0]))
            pulled=self.model.iterators.pull(self,node,source);current=self.fresh();values=self.fresh()
            item=self.coerce(Expression(current,pulled.kind),wanted.element,node)
            code="{"+before+f"let mut {values}=Vec::<{self.rust_type(wanted.element)}>::new();loop{{let Some({current})=({pulled.code}) else{{break;}};{values}.push({item});}}"+wrap(values)+"}"
    elif name in {"min","max","sum"}:
        accumulator=self.fresh();member=self.fresh()
        if name=="sum":
            start=arguments[1]if len(arguments)==2 else Expression(self.literal(0),'int',0)
            # The float reducer reads the captured start again; keep it alive.
            code=f"{{let mut {accumulator}:{self.rust_type(wanted)}={self.coerce(Expression('('+start.code+').clone()',start.kind,start.constant),wanted,node)};"
            stream=arguments[0]
        elif len(arguments)>1:
            code=f"{{let mut {accumulator}={self.coerce(arguments[0],wanted,node)};"
            stream=None
            for candidate in arguments[1:]:
                value=Expression(self.coerce(candidate,wanted,node),wanted)
                comparison=self.comparison(ast.Lt()if name=="min"else ast.Gt(),value,Expression(accumulator,wanted),node)
                code+=f"if {comparison}{{{accumulator}={value.code};}}"
            code+=accumulator+"}"
        else:
            code=f"{{let mut {accumulator}:Option<{self.rust_type(wanted)}>=None;"
            stream=arguments[0]
        from .native_integer_mapping_folds import emit as mapping_fold
        mapped = mapping_fold(self,node,stream,accumulator,wanted) if name=="sum" else None
        if mapped is not None:
            code+=mapped+accumulator+"}"
        elif stream is not None:
            pull=None;unrolled=None
            if self.model.iterators.needs_source_cursor(stream.kind):
                before,stream=self.capture(self.model.iterators.construct(self,node,stream));code+=before
            if domain(stream.kind)=="iterator":
                pull=self.model.iterators.pull(self,node,stream);kind=pull.kind
            elif domain(stream.kind)=="list":
                iterator=f"{stream.code}.borrow().iter().cloned()";kind=stream.kind.element
            elif domain(stream.kind)=="tuple_sequence":
                iterator=f"{stream.code}.iter().cloned()";kind=stream.kind.element
            elif domain(stream.kind)=="range":
                iterator=f"{stream.code}.iter()";kind='int'
            elif domain(stream.kind)=="tuple" and bool(stream.kind.fields):
                fields=stream.kind.fields
                sequence_start=name=="sum"and all(domain(choice)in{"list","tuple","tuple_sequence"}for choice in _kinds_of(start.kind))
                if name=="sum"and len(set(fields))==1 and fields[0]not in{"int","bool","int_bool"}:
                    kind=fields[0]
                    iterator="["+",".join(f"{stream.code}.{i}.clone()"for i in range(len(fields)))+"].into_iter()"
                elif sequence_start and not all(field in{"int","bool","int_bool"}for field in fields):
                    # Concatenating a fixed heterogeneous tuple: one addition step per field.
                    held=self.fresh();code+=f"let {held}={stream.code};"
                    unrolled=[(f"{held}.{i}.clone()",field)for i,field in enumerate(fields)]
                    kind=fields[0]
                else:
                    kind=wanted if name!="sum"else'int'
                    values=[self.coerce(Expression(f"{stream.code}.{i}.clone()",old),kind,node)for i,old in enumerate(stream.kind.fields)]
                    iterator="["+",".join(values)+"].into_iter()"
            else:raise ClassUnsupported(node)
            def step(kind):
                nonlocal code
                from .native_types import EmptyType
                from .native_types import alternatives as _alternatives
                if name=="sum"and(domain(start.kind)=="list"or all(domain(choice)in{"tuple","tuple_sequence"}for choice in _alternatives(start.kind))):
                    if isinstance(kind,EmptyType):action=f"match {member}{{}};"
                    elif all(choice in {"int","bool","int_bool","float","none","str"}for choice in _alternatives(kind)):
                        # list.__add__ rejects a non-list operand; no scalar defines __radd__ for lists.
                        name_code=_type_name(self,Expression(member,kind),node)
                        family='list'if domain(start.kind)=="list"else'tuple'
                        message='format!("TypeError: can only concatenate '+family+' (not \\"{}\\") to '+family+'",'+name_code+')'
                        action=f"{accumulator}={_error(self,node,wanted,message).code};"
                    else:
                        value=self.binary(ast.Add(),Expression(accumulator+".clone()",wanted),Expression(member,kind),node,wanted,identity=("sum_sequence_add",))
                        action=f"{accumulator}={self.coerce(value,wanted,node)};"
                    ending=accumulator
                elif name=="sum"and not isinstance(kind,EmptyType)and any(getattr(choice,'_native_fraction',False)for choice in _alternatives(wanted)):
                    value=self.binary(ast.Add(),Expression(accumulator+".clone()",wanted),Expression(member,kind),node,wanted,identity=("sum_rational_add",))
                    action=f"{accumulator}={self.coerce(value,wanted,node)};"
                    ending=accumulator
                elif name=="sum"and not isinstance(kind,EmptyType)and({'float','complex'}&set(_alternatives(kind))or start.kind in {'float','complex'}):
                    from .native_float_sum import emit as emit_float_sum
                    setup,action,finish=emit_float_sum(self,node,start,kind,wanted,member,accumulator)
                    code+=setup
                    ending='{'+finish+accumulator+'}'
                elif name=="sum":
                    ending=accumulator
                    if isinstance(kind,EmptyType):
                        action=f"match {member}{{}};"
                        if start.kind=='float':
                            from .native_float_identity import wrap
                            # CPython finishes an exact float start as a new float even with no items.
                            ending=self.coerce(Expression(wrap(self,self.scalar(start).code,node),'float'),wanted,node)
                    elif 'none'in _alternatives(kind):
                        action=f"{accumulator}={_sum_optional(self,node,Expression(accumulator+'.clone()',wanted),Expression(member,kind),wanted)};"
                    else:
                        value=self.numeric.binary(ast.Add(),self.scalar(Expression(accumulator+".clone()",wanted)),self.scalar(Expression(member,kind)),node)
                        action=f"{accumulator}={self.coerce(value,wanted,node)};"
                else:
                    if isinstance(kind,EmptyType):action=f"match {member}{{}};"
                    else:
                        value=self.coerce(Expression(member,kind),wanted,node)
                        candidate=self.fresh();old=self.fresh()
                        comparison=self.comparison(ast.Lt()if name=="min"else ast.Gt(),Expression(candidate+".clone()",wanted),Expression(old+".clone()",wanted),node)
                        action=f"let {candidate}={value};let replace=match &{accumulator}{{Some({old})=>{comparison},None=>true}};if replace{{{accumulator}=Some({candidate});}}"
                    ending=self.at(f'{accumulator}.ok_or_else(||"ValueError: {name}() iterable argument is empty".to_owned())',node)
                return action,ending
            if unrolled is not None:
                for field_code,field in unrolled:
                    action,ending=step(field)
                    code+=f"{{let {member}={field_code};{action}}}"
                code+=ending+"}"
            else:
                action,ending=step(kind)
                if pull is not None:code+=f"loop{{let Some({member})=({pull.code}) else{{break;}};{action}}}{ending}}}"
                else:code+=f"for {member} in {iterator}{{{action}}}{ending}}}"
    if code is None:
        raise ClassUnsupported(node,f"captured builtin {name!r} needs an iterator/object protocol not implemented by this typed builtin adapter",proof="builtin result/iterator representation")
    if (raw_kind=="str"and name=="input"and getattr(self,'text_view_receiver',None)is node and wanted=='str'
            and isinstance(node.func,ast.Name)and(self.plan.index,id(node.func))not in self.model.records):
        # Only a direct builtin call: an alias call site stores a typed text value.
        # The caller only views this fresh line as &str (word parsing), so
        # the owned String is used directly without a NativeText copy.
        if getattr(self,'text_view_static',False)and not arguments:
            # Nothing else reads input while the words are parsed, so the
            # line can live in one reused buffer.
            self.model.input_line_view=True
            return Expression(self.at("class_read_line_view(&class_scope)",node),wanted)
        return Expression(code,wanted)
    if raw_kind=="str":code=f"NativeText::from({code})"
    return self.encoded(code,raw_kind,wanted,node)
