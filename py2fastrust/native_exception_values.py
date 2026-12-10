"""Finite builtin exception identities, typed argument payloads, and explicit raise."""
import ast
from dataclasses import dataclass

from .native_special_exceptions import OS_PARENTS


PARENTS={'BaseException':None,'Exception':'BaseException','LookupError':'Exception',
         'IndexError':'LookupError','ValueError':'Exception','TypeError':'Exception',
         'RuntimeError':'Exception','StopIteration':'Exception',
         # Builtin classes whose str() is the ordinary BaseException text.
         'ArithmeticError':'Exception','OverflowError':'ArithmeticError','ZeroDivisionError':'ArithmeticError',
         'FloatingPointError':'ArithmeticError','AssertionError':'Exception','NotImplementedError':'RuntimeError',
         'RecursionError':'RuntimeError','EOFError':'Exception','BufferError':'Exception','ExceptionGroup':'Exception'}
PARENTS.update(OS_PARENTS)
PARENTS.update({'KeyError':'LookupError','UnicodeError':'ValueError','UnicodeDecodeError':'UnicodeError'})
NAMES=frozenset(PARENTS)
PARENTS['CycleError']='ValueError'


def exception_subclass(name,parent):
    """Whether exception class ``name`` derives from ``parent`` (names or ExceptionClass values)."""
    if isinstance(name,ExceptionClass):
        while name.parent is not None:
            if name==parent:return True
            name=name.parent
        name=name.name
    if isinstance(parent,ExceptionClass):
        if parent.parent is not None:return False
        parent=parent.name
    while name is not None:
        if name==parent:return True
        name=PARENTS.get(name)
    return False


@dataclass(frozen=True)
class ExceptionClass:
    name:str
    # A source exception class (``class E(ValueError): pass``) carries its
    # parent ExceptionClass and a per-program number; builtin classes do not.
    parent:object=None
    ordinal:int|None=None
    _native_exception_class=True
    _native_reference_cloneable=True
    _native_stored_reference=True
    _native_python_type_name='type'

    @property
    def rust_name(self):return self.name if self.ordinal is None else 'User'+str(self.ordinal)

    @property
    def _native_kind_tag(self):return 'exception_class_'+self.rust_name


CLASSES={name:ExceptionClass(name)for name in PARENTS}


@dataclass(frozen=True)
class ExceptionValue:
    record:object
    _native_exception_value=True
    _native_reference_cloneable=True
    _native_stored_reference=True

    @property
    def _native_kind_tag(self):return 'exception_value_'+str(self.record.index)

    @property
    def _native_python_type_name(self):return self.record.owner.name

    @property
    def _native_owned_kinds(self):
        from .native_classes import shape
        return tuple(shape(value)for value in self.record.arguments)


@dataclass(eq=False)
class Constructor:
    index:int
    owner:ExceptionClass
    arguments:tuple
    result:object
    node:object
    error:str|None=None
    potentially_stored:bool=False
    initializer:object=None


def requires_frames(unit,analysis):
    recorded={site for facts in analysis.scopes.values()for site in set(facts.expressions)|set(facts.values)}
    nodes={unit.ordinal(node):node for node in ast.walk(unit.tree)}
    if any(site in recorded and isinstance(node,ast.Name)and node.id in NAMES for site,node in nodes.items()):return True
    return any(isinstance(node,ast.Raise)for node in nodes.values())


def is_stop(emitter,error):
    if emitter.model.exceptions.used:return 'class_exception_is_stop(&'+error+')'
    return error+'.message=="StopIteration"||'+error+'.message.starts_with("StopIteration:")'


def stop_iteration(emitter,node,wanted):
    if emitter.model.exceptions.used:
        visible=getattr(emitter,'exception_origin_visible',True)
        visible=str(visible).lower()if isinstance(visible,bool)else visible
        return 'class_exception_stop_iteration::<'+emitter.rust_type(wanted)+'>('+str(node.lineno)+','+emitter.location_code()+','+visible+')?'
    return emitter.at('Err::<'+emitter.rust_type(wanted)+',String>("StopIteration".to_owned())',node)


def closed_argument(kind):
    from .native_types import ListType,TupleType,TupleSequenceType,EmptyType,alternatives
    if kind is None:return True
    for part in alternatives(kind):
        if isinstance(part,EmptyType)or part in {'int','bool','int_bool','float','str','bytes','none'}:continue
        if isinstance(part,(ListType,TupleSequenceType))and closed_argument(part.element):continue
        if isinstance(part,TupleType)and all(closed_argument(field)for field in part.fields):continue
        return False
    return True


class Exceptions:
    def __init__(self,model):
        self.model=model;self.records=[];self.constructors={};self.names={};self.raises={}
        self.protocol_required=False
        self.identity_sites={}
        self.repr_records=set()
        model.generator_exception_protocol=self

    @property
    def used(self):return bool(self.names or self.records or self.raises or self.protocol_required)

    def require(self,node):
        self.protocol_required=True

    def observe_identity(self,plan,node):
        self.identity_sites[(plan.index,id(node))]=node

    def validate(self):
        from .native_classes import ClassUnsupported,shape
        from .native_types import alternatives,TupleType
        from .native_integer_digit_limits import validate_payload
        from .native_exception_groups import is_group
        if getattr(self.model,'native_exception_groups_used',False) and getattr(self.model,'native_group_args_demands',()):
            node=next(iter(self.model.native_group_args_demands.values()))
            raise ClassUnsupported(node,'ExceptionGroup.args needs the retained original argument sequence',
                                   proof='typed ExceptionGroup argument metadata')
        for record in self.records:
            if is_group(record.owner):continue
            validate_payload(self.model,TupleType(tuple(shape(value)for value in record.arguments)),
                             record.node,'An explicit exception argument tuple')
            if record.initializer is not None and record.initializer.error is None:
                for name,field in record.initializer.owner.fields.items():
                    if not closed_argument(shape(field.cell)):
                        raise ClassUnsupported(record.node,'source exception field '+repr(name)+' needs an exception payload lifetime adapter; only closed builtin values and containers are retained',
                                               types=(('field',shape(field.cell)),),proof='source exception field ownership')
        retained=any(isinstance(kind,ExceptionValue)and kind.record.potentially_stored
                     for site in self.raises.values()if site is not None for kind in alternatives(shape(site[0])))
        if retained and self.identity_sites:
            node=next(iter(self.identity_sites.values()))
            raise ClassUnsupported(node,'id() together with a raised stored exception can observe local objects retained by Python traceback frames; native exceptions retain typed arguments and logical traceback locations, but complete native frame-root retention is not implemented',proof='object identity and retained exception frame roots')

    def name(self,plan,node,environment):
        from .native_classes import ClassUnsupported
        if isinstance(node,ast.Name):
            from .native_user_exceptions import user_class
            user=user_class(self.model,plan,node)
            if user is not None:
                self.names[(plan.index,id(node))]=user
                return self.model.cell(plan,node,user)
        if not isinstance(node,ast.Name)or node.id not in NAMES:return None
        name=self.model.resolved_name(plan,node)
        binding=self.model.namespace.owners.get(self.model.unit.ordinal(node))
        if binding is None or not self.model.module_owner(binding.owner):return None
        if name in environment or name in self.model.classes or name in self.model.functions or name in self.model.global_symbols:return None
        if name in self.model.global_written_names:
            raise ClassUnsupported(node,'this builtin exception class also has a module-owned write; mutable builtin exception namespace fallback is not implemented',proof='canonical exception-class binding ownership')
        linker=getattr(self.model,'module_linker',None)
        if linker is not None and 'builtins'in linker.modules:
            key=self.model.unit.global_name('builtins',node.id)
            if key in self.model.namespace.incoming or key in self.model.namespace.active:
                raise ClassUnsupported(node,'this exception-class read may observe a modified builtins namespace; mutable exception-class fallback is not implemented',proof='unmodified canonical exception class')
        kind=CLASSES[node.id];self.names[(plan.index,id(node))]=kind
        return self.model.cell(plan,node,kind)

    def read(self,emitter,node):
        from .native_classes import Expression
        kind=self.names.get((emitter.plan.index,id(node)))
        return None if kind is None else Expression('ClassExceptionClass'+kind.rust_name,kind)

    def construct(self,plan,node,owner,positional,keywords,*,arguments=None,environment=None):
        from .native_classes import Cell,ClassUnsupported,shape
        key=plan.index,id(node),owner
        if key not in self.constructors:
            record=Constructor(len(self.records),owner,tuple(Cell()for _ in positional),Cell(),node)
            if not isinstance(node,ast.Raise):
                parent=self.model.generators.parents.get(id(node))
                record.potentially_stored=not(isinstance(parent,ast.Raise)and parent.exc is node)
            self.constructors[key]=record;self.records.append(record)
            self.model.contribute(record.result,Cell(ExceptionValue(record)),node)
        record=self.constructors[key]
        if len(record.arguments)!=len(positional):
            raise ClassUnsupported(node,'this exception constructor receives a runtime-varying argument count; a typed exception-argument sequence adapter is not implemented',proof='finite exception argument tuple layout')
        from .native_exception_groups import is_group,constructor_error
        if is_group(owner):
            self.model.native_exception_groups_used=True
            record.error=constructor_error(self.model,node,positional,keywords)
            return record
        for slot,value in zip(record.arguments,positional):
            if not closed_argument(shape(value)):
                raise ClassUnsupported(node,'this exception argument requires custom repr/str or recursive exception-object ownership; the typed exception payload currently supports closed builtin values and finite builtin containers',types=(('argument',shape(value)),),proof='closed exception argument display and ownership')
            self.model.contribute(slot,value,node)
        from .native_user_exceptions import state_layout
        layout=state_layout(self.model,owner)
        if layout is not None:
            from .call_semantics import CallArguments
            from .native_class_constructor_calls import analyze
            from .native_module_linking import ClassReferenceType
            record.initializer=analyze(self.model.callable_cells,plan,node,ClassReferenceType(layout.index),
                                       arguments if arguments is not None else CallArguments((),()),
                                       positional,keywords,environment,identity=('exception_init',owner))
            record.error=record.initializer.error
        else:
            record.error=owner.name+'() takes no keyword arguments'if keywords else None
            from .native_special_exceptions import decoder
            if decoder(record) and not keywords and len(positional)!=5:
                record.error=f'function takes exactly 5 arguments ({len(positional)} given)'
        return record

    def emit_construct(self,emitter,node,record,positional,keywords,wanted):
        from .native_classes import Expression,shape
        from .native import _string
        if record.error:
            message=record.error if record.initializer is not None else 'TypeError: '+record.error
            code=emitter.at('Err::<'+emitter.rust_type(wanted)+',String>('+_string(message)+'.to_owned())',node)
            return Expression(code,wanted)
        from .native_exception_groups import is_group,emit_constructor
        if is_group(record.owner):return emit_constructor(emitter,node,record,positional,wanted)
        fields=[emitter.coerce(value,shape(slot),node)for value,slot in zip(positional,record.arguments)]
        args='('+','.join(fields)+(','if len(fields)==1 else'')+')'
        from .native_special_exceptions import initialize
        setup,state=initialize(emitter,node,record,positional)
        if record.initializer is not None:
            from .native_classes import InstanceType
            from .native_class_constructor_calls import emit
            from .native_module_linking import ClassReferenceType
            owner=record.initializer.owner
            module=emitter.model.module_linker.modules[owner.module_name]
            from .native_class_inheritance import publication_fields
            base=publication_fields(emitter.model,owner)
            reference=f'Rc::new(ClassClassReference{{definition:{owner.index},module:{emitter.import_module(module,node)}{base}}})'
            setup,held=emitter.capture(Expression(reference,ClassReferenceType(owner.index)))
            kind=InstanceType(emitter.model.class_key(owner))
            cloned=tuple(Expression('('+value.code+').clone()',value.kind,value.constant)for value in positional)
            constructed=emit(emitter,node,record.initializer,held,cloned,keywords,kind)
            before,instance=emitter.capture(Expression(constructed,kind))
            setup+=before
            state=',state:'+instance.code
        code=f'Rc::new(ClassExceptionValue{record.index}{{payload:Rc::new(ClassExceptionPayload{record.index}{{args:{args}{state}}}),trace:class_exception_state_new(&class_scope)}})'
        if setup:code='{'+setup+code+'}'
        return emitter.encoded(code,ExceptionValue(record),wanted,node)

    def analyze_raise(self,plan,node,environment):
        from .native_classes import ClassUnsupported,shape
        from .native_types import alternatives
        if node.cause is not None and node.exc is None:
            raise ClassUnsupported(node,'a bare raise cannot take a cause',proof='raise statement syntax')
        if node.exc is None:
            # A bare raise lexically inside an except clause of the same function re-raises that
            # clause's exception; elsewhere the active exception is dynamic and stays unsupported.
            if id(node) in _handler_reraises(self.model):
                self.raises[(plan.index,id(node))]=None
                return
            raise ClassUnsupported(node,'bare raise outside a lexically enclosing except clause requires the dynamic active exception object; that active-exception namespace is not implemented',proof='active exception object for bare raise')
        value=self.model.expression(plan,node.exc,environment)
        cause=self.model.expression(plan,node.cause,environment)if node.cause is not None else None
        records={}
        for kind in alternatives(shape(value)):
            if isinstance(kind,ExceptionClass):records[kind]=self.construct(plan,node,kind,[],[],environment=environment)
        self.raises[(plan.index,id(node))]=(value,records)
        if node.cause is not None:
            # raise X from Y: Y is an exception class (instantiated), an instance or None (do_raise).
            constructed={}
            for kind in alternatives(shape(cause)):
                if isinstance(kind,ExceptionClass):constructed[kind]=self.construct(plan,node.cause,kind,[],[],environment=environment)
            if not hasattr(self,'causes'):self.causes={}
            self.causes[(plan.index,id(node))]=(cause,constructed)

    def emit_raise(self,emitter,node):
        from .native_classes import Expression
        from .native_unions import project,union_kind
        site=self.raises[(emitter.plan.index,id(node))]
        if site is None:
            active=getattr(emitter,'active_exceptions',None)
            assert active, 'bare raise outside an emitted except clause'
            return '{return Err('+active[-1]+'.clone());}'
        value,records=site
        before,current=emitter.capture(emitter.expression(node.exc))
        cause_site=getattr(self,'causes',{}).get((emitter.plan.index,id(node)))
        attach=''
        if cause_site is not None:
            setup,cause=emitter.capture(emitter.expression(node.cause))
            before+=setup
            attach=self._cause(emitter,node,cause,cause_site[1])
        def branch(kind,code):
            setup=''
            if isinstance(kind,ExceptionClass):
                record=records[kind]
                constructed=self.emit_construct(emitter,node,record,[],[],ExceptionValue(record))
                setup,item=emitter.capture(constructed)
            elif isinstance(kind,ExceptionValue):item=Expression('('+code+').clone()',kind)
            else:
                return '{'+emitter.at('Err::<(),String>("TypeError: exceptions must derive from BaseException".to_owned())',node)+';}'
            error=emitter.fresh()
            from .native_exception_groups import is_group
            group=is_group(item.kind.record.owner)
            mutable='mut 'if attach or group else ''
            created=f'let {mutable}{error}=class_exception_raise({item.code}.payload.clone(),{item.code}.trace.clone(),{node.lineno},{emitter.location_code()});'
            if group:created+=f'{error}.group=Some({item.code}.group.clone());class_exception_sync(&{error});'
            return '{'+setup+created+attach.replace('__ERROR__',error)+f'return Err({error});'+'}'
        return before+(project(current.kind,current.code,branch)if union_kind(current.kind)else branch(current.kind,current.code))+';'

    def _cause(self,emitter,node,cause,constructed):
        """Statements setting __cause__ (and __suppress_context__) on the raised error named __ERROR__."""
        from .native_classes import Expression
        from .native_unions import project,union_kind
        location=emitter.location_code()
        def error_of(item,kind):
            from .native_exception_groups import is_group
            if is_group(kind.record.owner):
                return (f'class_group_item(({item}).payload.clone(),({item}).trace.clone(),'
                        f'Some(({item}).group.clone()),{node.lineno},{location})')
            held,snapshot,made=emitter.fresh(),emitter.fresh(),emitter.fresh()
            return ('{let '+held+'=('+item+').trace.clone();let '+snapshot+'={'+held+'.borrow().clone()};match '+snapshot+'{Some(mut '+made+')=>{'+made+'.origin=Some('+held+');'+made+'},'
                    'None=>{let mut '+made+'=native_error(String::new(),'+str(node.lineno)+','+location+');'+made+'.frames.clear();'+made+'.origin_visible=false;'
                    +made+'.exception_kind=Some(('+item+').payload.class_kind());'+made+'.message=('+item+').payload.class_message();'+made+'.payload=Some(('+item+').payload.clone());'
                    +made+'.origin=Some('+held+');'+made+'}}}')
        def branch(kind,code):
            if kind=='none':return 'None'
            if isinstance(kind,ExceptionClass):
                setup,item=emitter.capture(self.emit_construct(emitter,node.cause,constructed[kind],[],[],ExceptionValue(constructed[kind])))
                return '{'+setup+'Some(Box::new('+error_of(item.code,item.kind)+'))}'
            if isinstance(kind,ExceptionValue):return 'Some(Box::new('+error_of('('+code+')',kind)+'))'
            return emitter.at('Err::<Option<Box<NativeError>>,String>("TypeError: exception causes must derive from BaseException".to_owned())',node)
        value=project(cause.kind,cause.code,branch)if union_kind(cause.kind)else branch(cause.kind,cause.code)
        return '__ERROR__.cause='+value+';__ERROR__.suppress_context=true;class_exception_sync(&__ERROR__);'

    def payloads(self,emitter):
        from .native_classes import Expression,shape
        from .native_types import TupleType
        from .native import _string
        classes={kind.rust_name for kind in self.names.values()}|{record.owner.rust_name for record in self.records}
        result=['#[derive(Clone,Copy)]\nstruct ClassExceptionClass'+name+';'for name in sorted(classes)]
        from .native_exception_groups import is_group,payload as group_payload
        for record in self.records:
            if is_group(record.owner):
                typed_args=('fn class_any(&self)->&dyn std::any::Any{self}'
                            if getattr(self.model,'native_caught_exception_args',False)else'')
                result.extend(group_payload(record,typed_args))
                continue
            kinds=tuple(shape(value)for value in record.arguments)
            for kind in kinds:
                if kind is None or not closed_argument(kind):
                    from .native_classes import ClassUnsupported
                    raise ClassUnsupported(record.node,'exception constructor argument layout remains unresolved before emission',proof='complete typed exception argument tuple')
            kind=TupleType(kinds);rust=emitter.rust_type(kind)
            arguments=[Expression('self.args.'+str(i)+'.clone()',field)for i,field in enumerate(kinds)]
            text='String::new()'if not arguments else emitter.show(arguments[0],record.node)if len(arguments)==1 else emitter.show(Expression('self.args.clone()',kind),record.node)
            from .native_special_exceptions import identity_code, payload_fields, repr_arguments, text as special_text
            kind_code, name_code=identity_code(record)
            text=special_text(emitter,record,arguments,text)
            state=payload_fields(record)
            if record.initializer is not None and record.initializer.error is None:
                state=',state:ClassHandle_'+str(record.initializer.owner.index)
            result.append(f'struct ClassExceptionPayload{record.index}{{args:{rust}{state}}}')
            result.append(f'impl std::fmt::Debug for ClassExceptionPayload{record.index}{{fn fmt(&self,f:&mut std::fmt::Formatter<\'_>)->std::fmt::Result{{f.write_str('+_string(record.owner.name)+')}}')
            repr_method=''
            if record.index in self.repr_records:
                repr_args=repr_arguments(emitter,record,arguments)
                repr_method='fn class_repr(&self)->String{format!("{}({})",self.class_name(),'+repr_args+')}'
            typed_args = ('fn class_any(&self)->&dyn std::any::Any{self}'
                          if getattr(self.model, 'native_caught_exception_args', False) else '')
            result.append(f'impl ClassExceptionPayload for ClassExceptionPayload{record.index}{{fn class_kind(&self)->ClassExceptionKind{{'+kind_code+'}fn class_name(&self)->&\'static str{'+name_code+'}fn class_str(&self)->String{'+text+'}'+repr_method+typed_args+'}')
            result.append(f'struct ClassExceptionValue{record.index}{{payload:Rc<ClassExceptionPayload{record.index}>,trace:Rc<RefCell<Option<NativeError>>>}}')
        return '\n'.join(result)


def show(emitter,value,node,representation=False):
    from .native import _string
    if isinstance(value.kind,ExceptionClass):
        qualified=value.kind.name if value.kind.ordinal is None else '__main__.'+value.kind.name
        return _string("<class '"+qualified+"'>")+'.to_owned()'
    if representation:
        from .native_exception_groups import is_group
        if is_group(value.kind.record.owner):
            from .native_classes import ClassUnsupported
            raise ClassUnsupported(node,'repr(ExceptionGroup) needs the retained original child sequence',
                                   proof='ExceptionGroup constructor argument repr')
        emitter.model.exceptions.repr_records.add(value.kind.record.index)
    return value.code+'.payload.class_'+('repr'if representation else'str')+'()'


def comparison(operator,left,right):
    if not isinstance(operator,(ast.Is,ast.IsNot,ast.Eq,ast.NotEq)):return None
    values=(ExceptionClass,ExceptionValue)
    if not(isinstance(left.kind,values)or isinstance(right.kind,values)):return None
    same='false'
    if left.kind==right.kind:
        same='true'if isinstance(left.kind,ExceptionClass)else'Rc::ptr_eq(&'+left.code+',&'+right.code+')'
    return '!('+same+')'if isinstance(operator,(ast.IsNot,ast.NotEq))else same


def _handler_reraises(model):
    """ids of bare raise statements lexically inside an except clause, not crossing nested scopes."""
    cached=getattr(model,'native_handler_reraises',None)
    if cached is not None:return cached
    found=set()
    scopes=(ast.FunctionDef,ast.AsyncFunctionDef,ast.Lambda,ast.ClassDef)
    def visit(node):
        if isinstance(node,ast.Raise)and node.exc is None:found.add(id(node))
        if isinstance(node,scopes):return
        for child in ast.iter_child_nodes(node):visit(child)
    tree=getattr(getattr(model,'unit',None),'tree',None)
    if tree is not None:
        for node in ast.walk(tree):
            if isinstance(node,ast.ExceptHandler):
                for statement in node.body:visit(statement)
    model.native_handler_reraises=found
    return found
