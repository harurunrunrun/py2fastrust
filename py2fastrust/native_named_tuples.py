"""Canonical NamedTuple class factories over statically typed tuple payloads."""
import ast
from dataclasses import dataclass,field
from types import SimpleNamespace

from .call_semantics import FunctionSignature,normalize_call,CallBindingError
from .native_module_calls import BuiltinRef
from .native_types import NamedTupleType,TupleType

IDENTITY=BuiltinRef('typing','NamedTuple')
GENERIC_TYPES=frozenset({'dict','frozenset','list','set','tuple','type'})
PLAIN_TYPES=GENERIC_TYPES|{'bool','bytes','bytearray','complex','float','int','memoryview',
                          'object','range','slice','str'}


def _plain_type_expression(model,plan,node,environment):
    """Prove the annotation is composed only of immutable builtin types."""
    from .references import BuiltinIdentity

    def builtin(expression,allowed):
        return (isinstance(expression,ast.Name) and expression.id in allowed and
                model.builtin_identity(plan,expression,environment)==BuiltinIdentity(expression.id))

    if builtin(node,PLAIN_TYPES):return True
    if isinstance(node,ast.BinOp) and isinstance(node.op,ast.BitOr):
        elements=(node.left,node.right)
        none=tuple(isinstance(item,ast.Constant) and item.value is None for item in elements)
        return not all(none) and all(value or _plain_type_expression(model,plan,item,environment)
                                    for item,value in zip(elements,none))
    if isinstance(node,ast.Subscript) and builtin(node.value,GENERIC_TYPES):
        elements=node.slice.elts if isinstance(node.slice,ast.Tuple) else (node.slice,)
        return all((isinstance(item,ast.Constant) and (item.value is None or item.value is Ellipsis
                                                       or type(item.value) is str))
                   or _plain_type_expression(model,plan,item,environment) for item in elements)
    return False


@dataclass(frozen=True)
class RecordTag:
    record: object
    _native_tuple_record=True

    def kind(self,fields):return NamedTupleType(tuple(fields),self.record)

    def __repr__(self):return 'record['+self.record.nominal_name+']'


@dataclass(eq=False)
class Record:
    owner: object
    names: tuple
    annotations: tuple
    cells: tuple
    default_names: tuple
    signature: object
    reference_key: object
    validated: bool=False
    ready: bool=False
    defaults_mapping: object=None

    @property
    def nominal_name(self):return self.owner.node.name

    @property
    def nominal_key(self):return str(self.owner.index)

    @property
    def tag(self):return RecordTag(self)

    def kind(self):
        from .native_classes import shape
        return self.tag.kind(tuple(shape(value)for value in self.cells))


@dataclass
class RecordCall:
    record: Record
    result: object
    error: str|None=None


class NamedTuples:
    def __init__(self,namespaces):
        self.namespaces=namespaces
        self.model=namespaces.model
        self.records={}
        self.calls={}
        self.method_calls={}
        self.attributes={}

    def plan(self,owner):
        from .native_classes import Cell,ClassUnsupported
        node=owner.node
        if len(node.bases)!=1 or isinstance(node.bases[0],ast.Starred):
            raise ClassUnsupported(node,'class bases require inheritance/metaclass construction; no native factory is registered for this base layout',proof='canonical class factory base identity')
        names=[];annotations=[];present=set()
        for statement in node.body:
            if isinstance(statement,ast.AnnAssign)and isinstance(statement.target,ast.Name):
                name=statement.target.id
                if name.startswith('_')or name in names:
                    raise ClassUnsupported(statement,'NamedTuple field declarations need unique non-underscore names; this declaration is not supported',proof='NamedTuple declared field layout')
                names.append(name);annotations.append(statement.annotation)
            if isinstance(statement,ast.FunctionDef) and (
                    statement.decorator_list or self.namespaces.special_name(statement.name)
                    or statement.name in {'_fields','_field_defaults','_make','_replace','_asdict'}):
                raise ClassUnsupported(statement,'this NamedTuple method needs decorated or special runtime method publication',
                                       proof='ordinary NamedTuple source method')
        for statement in node.body:
            if isinstance(statement,ast.FunctionDef) and statement.name in names:
                raise ClassUnsupported(statement,'this NamedTuple method shares its name with a field',
                                       proof='separate NamedTuple field and method bindings')
            targets=statement.targets if isinstance(statement,ast.Assign)else(statement.target,)if isinstance(statement,(ast.AnnAssign,ast.AugAssign))and getattr(statement,'value',None)is not None else()
            for target in targets:
                for child in ast.walk(target):
                    if isinstance(child,ast.Name)and isinstance(child.ctx,ast.Store)and child.id in names:present.add(child.id)
            if isinstance(statement,ast.Delete):
                for target in statement.targets:
                    for child in ast.walk(target):
                        if isinstance(child,ast.Name)and isinstance(child.ctx,ast.Del):present.discard(child.id)
        defaults=tuple(name for name in names if name in present)
        if defaults and tuple(names[-len(defaults):])!=defaults:
            raise ClassUnsupported(node,'non-default NamedTuple fields after defaulted fields need the class factory validation error; this invalid default layout is not lowered',proof='NamedTuple trailing defaults')
        signature=FunctionSignature.declaration(('_cls',*names),default_names=defaults)
        record=Record(owner,tuple(names),tuple(annotations),tuple(Cell()for _ in names),defaults,signature,self.namespaces.key(owner,'\0record_definition'))
        self.records[owner.index]=record
        from .native_module_linking import ClassReferenceType
        namespace=self.model.namespace
        namespace.incoming.setdefault(record.reference_key,{})[('record_definition',self.model.unit.ordinal(node))]=Cell(ClassReferenceType(owner.index))
        namespace.active.add(record.reference_key);namespace.refresh(record.reference_key,node)
        fields=self.namespaces.member(owner,'_fields')
        self.namespaces.contribute(fields,Cell('tuple',tuple(Cell('str')for _ in names)),node,'record_fields')
        return record

    def prepare_definition(self,plan,node,environment):
        from .native_classes import ClassUnsupported,shape
        owner=self.model.classes[self.model.definition_name(node)]
        record=self.records.get(owner.index)
        if record is None:return
        value=self.model.expression(plan,node.bases[0],environment)
        kind=shape(value)
        if kind is None and not self.model.final:
            from .native_guard_flow import AnalysisPending
            raise AnalysisPending()
        if not getattr(kind,'_native_function_reference',False)or kind.targets!=(IDENTITY,):
            raise ClassUnsupported(node.bases[0],'this class base is not proved to be canonical typing.NamedTuple; inheritance and arbitrary metaclass factory construction are not implemented',types=(('base',kind),),proof='captured canonical NamedTuple factory identity')
        record.validated=True

    def finish_body(self,plan,environment):
        from .native_classes import ClassUnsupported,shape
        from .native_typing_aliases import AnnotationAlias
        from .native_module_linking import ClassReferenceType
        record=self.records.get(plan.class_body.index)if plan.class_body is not None else None
        if record is None:return
        for annotation in record.annotations:
            if isinstance(annotation,ast.Constant):
                if isinstance(annotation.value,str):
                    try:ast.parse(annotation.value,mode='eval')
                    except SyntaxError:
                        raise ClassUnsupported(annotation,'NamedTuple forward annotation text requires its runtime syntax-validation error; that metadata error adapter is not implemented',proof='NamedTuple forward annotation validation')from None
                continue
            if not isinstance(annotation,ast.Name):
                if _plain_type_expression(self.model,plan,annotation,environment):continue
                raise ClassUnsupported(annotation,'this NamedTuple field annotation needs expression evaluation and type validation after the class body; calls, subscriptions and attribute metadata are not implemented here',proof='ordered NamedTuple annotation evaluation')
            value=self.model.module_linker.pure_cell(plan,annotation,environment)
            kind=shape(value)if value is not None else None
            allowed=(kind is None or kind in {'int','bool','int_bool','float','none'}or
                     isinstance(kind,ClassReferenceType)or getattr(kind,'_native_function_reference',False)or
                     isinstance(kind,NamedTupleType)or isinstance(kind,AnnotationAlias)and kind.name in {'Any','NoReturn','Self','TypeAlias'})
            if not allowed:
                raise ClassUnsupported(annotation,'this NamedTuple annotation value needs its runtime typing metadata validation; the native factory does not erase that potentially failing protocol',types=(('annotation',kind),),proof='NamedTuple annotation validation without skipped effects')
        if not record.validated:return
        record.ready=True

    def snapshot(self):
        from .native_classes import shape
        return tuple((index,record.validated,record.ready,tuple(shape(value)for value in record.cells))for index,record in sorted(self.records.items()))

    def analyze_call(self,plan,node,owner,metadata,arguments,keywords):
        if owner.index not in self.records:return None
        site=self.bind_values(plan,node,owner,metadata,arguments,keywords)
        self.calls[(plan.index,id(node))]=site
        return site.result

    def bind_values(self,plan,node,owner,metadata,arguments,keywords,*,identity=None):
        from .native_classes import Cell
        record=self.records[owner.index]
        if not record.ready:
            from .native_guard_flow import AnalysisPending
            if not self.model.final:raise AnalysisPending()
            from .native_classes import ClassUnsupported
            raise ClassUnsupported(node,'NamedTuple construction has no completed canonical class body/default/annotation proof',proof='initialized NamedTuple factory')
        defaults={name:self.namespaces.field(self.namespaces.member(owner,name),node)for name in record.default_names}
        from .native_module_linking import ClassReferenceType
        try:bound=record.signature.bind([Cell(ClassReferenceType(owner.index))]+arguments,keywords,defaults).by_name
        except CallBindingError as error:
            from .native_aot_callables import binding_error
            target=SimpleNamespace(signature=record.signature,node=owner.node,qualified_name=owner.node.name+'.__new__')
            result=self.model.cell(plan,node,'none',identity=identity)
            return RecordCall(record,result,binding_error(target,metadata,error,implicit_count=1))
        for name,destination in zip(record.names,record.cells):self.model.contribute(destination,bound[name],node)
        result=self.model.cell(plan,node,record.tag,record.cells,identity=identity)
        return RecordCall(record,result)

    def emit_call(self,emitter,node):
        from .native_classes import Expression
        site=self.calls.get((emitter.plan.index,id(node)))
        if site is None:return None
        before,reference=emitter.capture(emitter.expression(node.func));lines=[before]
        positional=[];keywords=[]
        normalized=normalize_call(node)
        for argument in normalized.evaluation_order:
            before,value=emitter.capture(emitter.expression(argument.expression));lines.append(before)
            if argument.name is None:positional.append(value)
            else:keywords.append((argument.name,value))
        result=self.emit_values(emitter,node,site,reference,positional,keywords,emitter.kind(node))
        return Expression('{'+''.join(lines)+result.code+'}',result.kind)

    def emit_values(self,emitter,node,site,reference,positional,keywords,wanted):
        from .native_classes import Expression
        from .native import _string
        from .native_types import tuple_code
        record=site.record
        if site.error is not None:
            code=emitter.at(f'Err::<{emitter.rust_type(wanted)},String>({_string(site.error)}.to_owned())',node)
            return Expression(code,wanted)
        defaults={}
        for name in record.default_names:
            member=self.namespaces.member(record.owner,name)
            index=self.model.namespace.index(member.key);stored=dict(self.model.namespace.fields())[member.key]
            code=emitter.at(f'{{let value={reference.code}.module.borrow().value_{index}.clone();value.ok_or_else(||"RuntimeError: NamedTuple default is not initialized".to_owned())}}',node)
            defaults[name]=Expression(code,stored)
        bound=record.signature.bind([reference]+positional,keywords,defaults).by_name
        kind=record.kind()
        code=tuple_code(emitter.coerce(bound[name],field,node)for name,field in zip(record.names,kind.fields))
        return emitter.encoded(code,kind,wanted,node)

    def analyze_method_call(self,plan,node,receiver,environment):
        from .call_semantics import Argument,CallArguments
        from .native_aot_callables import analyze_values
        from .native_classes import ClassUnsupported,shape
        from .native_types import alternatives
        key=plan.index,id(node)
        self.method_calls.pop(key,None)
        kind=shape(receiver)
        name=self.model.resolved_name(plan,node.func)
        members=[choice for choice in alternatives(kind) if isinstance(choice,NamedTupleType)
                 and name in getattr(getattr(choice.record,'owner',None),'methods',{})]
        if not members:return None
        if not isinstance(kind,NamedTupleType):
            raise ClassUnsupported(node,'this NamedTuple method needs a single typed record receiver',
                                   proof='known NamedTuple receiver and class identity')
        record=kind.record
        if plan.module_name!=record.owner.module_name:
            raise ClassUnsupported(node,'calling a NamedTuple method from another module needs its retained defining class',
                                   proof='NamedTuple defining module context')
        member=self.namespaces.lookup(record.owner,name)
        if (member is None or member.descriptor!='function' or getattr(member,'source_binding_deleted',False)
                or getattr(member,'function_slot_writes',False)):
            raise ClassUnsupported(node,'the NamedTuple method has no retained ordinary source binding',
                                   proof='current NamedTuple method identity')
        self.namespaces.observe_method(member,node)
        try:arguments=normalize_call(node)
        except CallBindingError as error:
            raise ClassUnsupported(node,str(error),proof='NamedTuple method argument binding') from None
        positional=[];keywords=[]
        for argument in arguments.evaluation_order:
            value=self.model.expression(plan,argument.expression,environment)
            if argument.name is None:positional.append(value)
            else:keywords.append((argument.name,value))
        bound=CallArguments((Argument(node.func.value),)+arguments.positional,arguments.keywords)
        site=analyze_values(self.model.callable_cells,plan,node,self.namespaces.field(member,node),bound,
                            [receiver,*positional],keywords,environment,identity=('named_tuple_method',member.name))
        self.method_calls[key]=record,member,site
        return self.model.remember(plan,node,site.result)

    def emit_method_call(self,emitter,node):
        from .native_aot_callables import emit_values
        from .native_classes import Expression
        from .native_class_binding_contexts import CapturedClassContext
        from .native_module_linking import ClassReferenceType
        access=self.method_calls.get((emitter.plan.index,id(node)))
        if access is None:return None
        record,member,site=access
        before,receiver=emitter.capture(emitter.expression(node.func.value))
        index=self.model.namespace.index(record.reference_key)
        owner=emitter.fresh()
        reference=Expression(owner,ClassReferenceType(record.owner.index))
        before+=f'let {owner}={{class_scope.globals.borrow().value_{index}.clone().expect("initialized NamedTuple class")}};'
        setup,callee=emitter.capture(self.namespaces.emit_get(emitter,node,reference,member,instance=True))
        before+=setup
        positional=[receiver];keywords=[]
        for argument in normalize_call(node).evaluation_order:
            setup,value=emitter.capture(emitter.expression(argument.expression))
            before+=setup
            if argument.name is None:positional.append(value)
            else:keywords.append((argument.name,value))
        result=emit_values(emitter,node,site,callee,positional,keywords,emitter.kind(node),
                           captured_class_context=CapturedClassContext(member,reference))
        return Expression('{'+before+result.code+'}',result.kind)

    def analyze_attribute(self,plan,node,receiver,environment):
        from .native_classes import Cell,shape,ClassUnsupported
        from .native_named_tuple_descriptors import acquire
        from .native_types import alternatives
        from .native_union_sequences import branches
        from .native_unions import union_kind
        key=plan.index,id(node)
        self.attributes.pop(key,None)
        descriptor = acquire(self, plan, node, receiver)
        if descriptor is not None:
            return descriptor
        kind=shape(receiver)
        if union_kind(kind):
            choices=alternatives(kind)
            records=[choice.record for choice in choices if isinstance(choice,NamedTupleType)]
            if records and all(choice=='none' or isinstance(choice,NamedTupleType) for choice in choices):
                if not all(node.attr in record.names for record in records):
                    if len(records)>1:
                        raise ClassUnsupported(node,f'NamedTuple field {node.attr!r} needs a declared field on every possible record; alternative method, metadata and missing-field lookup are not implemented',
                                               types=(('receiver',kind),),proof='per-record NamedTuple field selection')
                    return None
                positions={record:record.names.index(node.attr) for record in records}
                result=self.model.cell(plan,node)
                for value in branches(receiver):
                    part=shape(value)
                    if isinstance(part,NamedTupleType):
                        # Keep the real field cell so mutable members retain
                        # their existing storage and aliasing constraints.
                        field=value.args[positions[part.record]]
                        if not self.model.namespace.contribute(result,field,node,force=True):
                            self.model.contribute(result,field,node)
                self.attributes[key]=('finite_field',positions,None)
                return self.model.remember(plan,node,result)
        if not isinstance(kind,NamedTupleType):return None
        record=kind.record
        if node.attr in record.names:
            index=record.names.index(node.attr)
            self.attributes[(plan.index,id(node))]=('field',record,index)
            return self.model.remember(plan,node,receiver.root().args[index])
        if node.attr=='_fields':
            self.attributes[(plan.index,id(node))]=('fields',record,None)
            return self.model.cell(plan,node,'tuple',tuple(Cell('str')for _ in record.names))
        if self.model.resolved_name(plan,node) in getattr(getattr(record,'owner',None),'methods',{}):
            raise ClassUnsupported(node,'storing a bound NamedTuple source method needs its retained record receiver and class',
                                   proof='direct NamedTuple method invocation')
        raise ClassUnsupported(node,f'NamedTuple member {node.attr!r} needs its inherited tuple method or class metadata descriptor adapter; that member is not implemented',types=(('receiver',kind),),proof='NamedTuple tuple/member protocol')

    def emit_attribute(self,emitter,node):
        from .native_classes import Expression
        from .native import _string
        from .native_types import tuple_code
        site=self.attributes.get((emitter.plan.index,id(node)))
        if site is None:return None
        operation,record,index=site
        if operation in {'descriptor', 'descriptor_doc'}:
            receiver = emitter.expression(node.value)
            result = '()' if operation == 'descriptor' else 'NativeText::from(' + _string(index.doc) + ')'
            return Expression('{let _=' + receiver.code + ';' + result + '}', emitter.kind(node))
        before,value=emitter.capture(emitter.expression(node.value))
        if operation=='finite_field':
            from .native_unions import project
            wanted=emitter.kind(node)
            message=_string(f"AttributeError: 'NoneType' object has no attribute {node.attr!r}")
            def arm(kind,code):
                if kind=='none':
                    return emitter.at(f'Err::<{emitter.rust_type(wanted)},String>({message}.to_owned())',node)
                position=record[kind.record]
                return emitter.coerce(Expression(f'({code}).{position}.clone()',kind.fields[position]),wanted,node)
            return Expression('{'+before+project(value.kind,value.code,arm)+'}',wanted)
        if operation=='field':code=f'{value.code}.{index}.clone()'
        else:code=tuple_code(f'NativeText::from({_string(name)})'for name in record.names)
        return Expression('{'+before+code+'}',emitter.kind(node))

    def emit_prepare_definition(self,emitter,node):
        owner=self.model.classes[self.model.definition_name(node)]
        if owner.index not in self.records:return ''
        return ''.join('let _='+emitter.expression(base).code+';'for base in node.bases)

    def emit_retain_definition(self,emitter,node,owner,value):
        from .native_classes import Expression
        from .native_module_linking import ClassReferenceType
        record=self.records.get(owner.index)
        if record is None:return ''
        index=self.model.namespace.index(record.reference_key)
        from .native_types import tuple_code
        from .native import _string
        fields=self.namespaces.member(owner,'_fields')
        metadata=Expression(tuple_code('NativeText::from('+_string(name)+')'for name in record.names),TupleType(tuple('str'for _ in record.names)))
        setup = f'class_scope.globals.borrow_mut().value_{index}=Some(({value}).clone());'
        setup += self.namespaces.emit_store(emitter,fields,metadata,node)
        mapping = record.defaults_mapping
        if mapping is None:
            return setup
        mapping.emitted = True
        mappings = self.model.mappings
        defaults = Expression(emitter.fresh(), mapping.kind)
        reference = Expression(value, ClassReferenceType(owner.index))
        setup += f'let {defaults.code}={mappings._new(emitter,mapping)};'
        for name in record.default_names:
            default = self.namespaces.emit_get(emitter,node,reference,self.namespaces.member(owner,name))
            key = Expression('NativeText::from(' + _string(name) + ')', 'str')
            setup += mappings._set(emitter,node,defaults,key,default)
        return setup + self.namespaces.emit_store(emitter,self.namespaces.member(owner,'_field_defaults'),defaults,node)

    def demand_defaults_mapping(self, owner, node):
        from .native_classes import Cell

        record = self.records.get(owner.index)
        if record is None:
            return
        mappings = self.model.mappings
        if record.defaults_mapping is None:
            record.defaults_mapping = mappings.record(owner.body_plan or self.model.module, owner.node, 'dict')
        mapping = record.defaults_mapping
        mappings.contribute_key(mapping, Cell('str'), node)
        for name in record.default_names:
            field = self.namespaces.field(self.namespaces.member(owner, name), node)
            self.model.contribute(mapping.value, field, node)
        self.namespaces.contribute(self.namespaces.member(owner, '_field_defaults'),
                                   Cell(mapping.kind), owner.node, 'record_defaults')

    def class_member_guard(self,owner,name,node,*,writing=False):
        from .native_classes import ClassUnsupported
        record=self.records.get(owner.index)
        if record is None:return
        if name in record.names or writing and name in {'_fields','_field_defaults','_make','_replace','_asdict'}:
            raise ClassUnsupported(node,f'NamedTuple class member {name!r} needs its field/metadata descriptor object or mutation protocol; that adapter is not implemented',proof='NamedTuple field/metadata descriptor identity')

    def local_store_guard(self,owner,name,node):
        from .native_classes import ClassUnsupported
        record = self.records.get(owner.index)
        if record is None:return
        if name in {'_fields','_field_defaults','_make','_replace','_asdict'}:
            raise ClassUnsupported(node,f'NamedTuple factory metadata {name!r} cannot be replaced by an ordinary class-body data store',proof='NamedTuple protected factory metadata')
        if isinstance(node, ast.alias) and name in record.names:
            raise ClassUnsupported(node, f'using an imported class attribute as the default for NamedTuple field {name!r} needs its factory default binding',
                                   proof='NamedTuple imported field default')


def show(emitter,value,node):
    from .native import _string
    from .native_classes import Expression
    record=value.kind.record
    if not record.names:return _string(record.nominal_name+'()')+'.to_owned()'
    parts=[f'{_string(name+"=")}.to_owned()+&('+emitter.show(Expression(f'{value.code}.{index}.clone()',kind),node,True)+')'for index,(name,kind)in enumerate(zip(record.names,value.kind.fields))]
    return f'format!("{{}}({{}})",{_string(record.nominal_name)},['+','.join(parts)+'].join(", "))'
