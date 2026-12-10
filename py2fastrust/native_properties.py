"""Owned canonical property descriptors and original source callback sites."""
import ast
from dataclasses import dataclass

from .native_types import EMPTY,EmptyType,alternatives
from .native_class_metadata import source_docstring

METADATA_FIELDS = {'fget': 0, 'fset': 1, 'fdel': 2, '__doc__': 3}


def metadata_receiver(kind, name):
    return name in METADATA_FIELDS and all(isinstance(branch, PropertyType) for branch in alternatives(kind))


@dataclass(frozen=True)
class PropertyType:
    record:object
    _native_property=True
    _native_stored_reference=True
    _native_reference_cloneable=True
    _native_python_type_name='property'

    @property
    def _native_kind_tag(self):return 'property_'+str(self.record.index)

    @property
    def _native_owned_kinds(self):
        from .native_classes import shape
        return tuple(shape(value)for value in self.record.fields if shape(value)is not None)

    def __repr__(self):return 'PropertyType('+str(self.record.index)+')'


@dataclass(eq=False)
class PropertyRecord:
    index:int
    node:object
    fields:tuple

    @property
    def kind(self):return PropertyType(self)


@dataclass
class Access:
    members:tuple
    owner:object
    callbacks:dict
    result:object


class Properties:
    def __init__(self,model):
        self.model=model;self.records=[];self.constructors={};self.accesses={}
        self.metadata_reads={}
        from .native_owned_kinds import register
        register(model,lambda:(record.kind for record in self.records))
        from .native_callback_effects import register as register_effects
        register_effects(model,lambda plan,node:any(key[:2]==(plan.index,id(node))for key in self.accesses))

    def snapshot(self):
        from .native_classes import shape
        return tuple(tuple(shape(value)for value in record.fields)for record in self.records)

    def record(self,plan,node,identity=None):
        key=plan.index,id(node),identity
        record=self.constructors.get(key)
        if record is None:
            from .native_classes import Cell
            record=PropertyRecord(len(self.records),node,tuple(Cell()for _ in range(4)))
            self.records.append(record);self.constructors[key]=record
        return record

    def construct(self,plan,node,values,identity=None):
        from .native_classes import Cell,ClassUnsupported,shape,domain
        from .native_aot_callables import function_kind
        record=self.record(plan,node,identity)
        for name,value in zip(('fget','fset','fdel','doc'),values):
            kind=shape(value)
            if name=='fget'and kind is not None:
                # A custom callable can execute __getattribute__ while property
                # obtains its implicit doc. Sealed source/builtin callables and
                # builtin values have no such source callback.
                for branch in alternatives(kind):
                    if not function_kind(branch)and domain(branch)not in {'none','int','bool','int_bool','float','str','bytes','tuple','tuple_sequence','list'}:
                        raise ClassUnsupported(node,'property getter construction needs this callable object\'s __doc__/__getattribute__ and retained invocation protocols; only sealed compiled callables and closed builtin values are supported',types=(('fget',branch),),proof='property getter metadata and callable ownership')
        for target,value in zip(record.fields,values):
            if not self.model.namespace.contribute(target,value,node,force=True):self.model.contribute(target,value,node)
        return Cell(record.kind)

    def emit_construct(self,emitter,node,values,identity=None,*,name="None"):
        from .native_classes import Expression,shape
        record=self.constructors[emitter.plan.index,id(node),identity]
        fields=','.join(name+':'+emitter.coerce(value,shape(target),node)for name,target,value in zip(('fget','fset','fdel','doc'),record.fields,values))
        code='Rc::new(ClassProperty_'+str(record.index)+'{'+fields+',name:RefCell::new('+name+')})'
        return Expression(code,record.kind)

    def getter_docs(self, kind, node):
        from .native_aot_callables import function_kind
        from .native_classes import ClassUnsupported

        if kind == 'none':
            return {}
        plans = self.model.callable_cells.plans
        if function_kind(kind) and kind.targets and all(isinstance(target, int) and target in plans for target in kind.targets):
            return {target: source_docstring(plans[target].node) for target in kind.targets}
        raise ClassUnsupported(node, 'property.__doc__ needs the getter object\'s __doc__; implicit documentation is implemented for sealed source functions',
                               types=(('getter', kind),), proof='property getter documentation')

    def analyze_metadata(self, plan, node, receiver):
        from .native_classes import Cell, shape
        from .native_guard_flow import AnalysisPending

        kind = shape(receiver)
        if not metadata_receiver(kind, node.attr):
            metadata_guard(node, kind)
            return None
        index = METADATA_FIELDS[node.attr]
        result = self.model.cell(plan, node)
        for choice in alternatives(kind):
            field = choice.record.fields[index]
            if index != 3:
                self.model.namespace.contribute(result, field, node, force=True)
                continue
            for explicit in alternatives(shape(field)):
                if explicit is None:
                    raise AnalysisPending()
                if explicit != 'none':
                    self.model.namespace.contribute(result, self.model.cell_for_kind(explicit), node, force=True)
                    continue
                getter = shape(choice.record.fields[0])
                if getter is None and not self.model.final:
                    raise AnalysisPending()
                for source in alternatives(getter):
                    docs = self.getter_docs(source, node)
                    for text in docs.values() if docs else (None,):
                        self.model.namespace.contribute(result, Cell('none' if text is None else 'str'), node, force=True)
        self.metadata_reads[plan.index, id(node)] = index
        return result

    def emit_metadata(self, emitter, node, wanted):
        from .native import _string
        from .native_callable_carriers import dispatch
        from .native_classes import Expression, shape
        from .native_unions import project

        index = self.metadata_reads.get((emitter.plan.index, id(node)))
        if index is None:
            return None
        setup, owner = emitter.capture(emitter.expression(node.value))

        def doc_value(text):
            value = Expression('()', 'none') if text is None else Expression('NativeText::from(' + _string(text) + ')', 'str')
            return emitter.coerce(value, wanted, node)

        def read(kind, code):
            field = shape(kind.record.fields[index])
            if index != 3:
                return emitter.coerce(Expression('(' + code + ').' + node.attr + '.clone()', field), wanted, node)

            def read_doc(explicit, value):
                if explicit != 'none':
                    return emitter.coerce(Expression('(' + value + ').clone()', explicit), wanted, node)

                def read_getter(source, getter):
                    docs = self.getter_docs(source, node)
                    if not docs:
                        return doc_value(None)
                    return dispatch(emitter, source, getter, lambda target, _: doc_value(docs[target]), borrow=True)

                return project(shape(kind.record.fields[0]), '(' + code + ').fget', read_getter)

            return project(field, '(' + code + ').doc', read_doc)

        return Expression('{' + setup + project(owner.kind, owner.code, read) + '}', wanted)

    def property_member(self,plan,node,owner):
        from .native_classes import InstanceType,shape,ClassUnsupported
        kind=shape(owner)
        if not isinstance(kind,InstanceType):
            for branch in alternatives(kind):
                if not isinstance(branch,InstanceType):continue
                declaration=self.model.classes[branch.name]
                member=self.model.class_namespaces.lookup(declaration,self.model.resolved_name(plan,node))
                if member is None:continue
                members=self.model.class_namespaces.lookup_chain(member,node) if member.data_slot_optional else (member,)
                if any(candidate.descriptor=='property' or any(isinstance(item,PropertyType)
                       for item in alternatives(shape(self.model.class_namespaces.field(candidate,node)))) for candidate in members):
                    raise ClassUnsupported(node,'this finite receiver union includes a property data descriptor; per-receiver getter/setter/deleter projection and missing-attribute alternatives are not implemented',types=(('receiver',kind),),proof='finite receiver property descriptor projection')
            return None
        declaration=self.model.classes[kind.name]
        member=self.model.class_namespaces.lookup(declaration,self.model.resolved_name(plan,node))
        if member is None:return None
        value=self.model.class_namespaces.field(member,node)
        kinds=alternatives(shape(value))
        members=tuple(self.model.class_namespaces.lookup_chain(member,node))
        types=(kind for candidate in members for kind in alternatives(shape(self.model.class_namespaces.field(candidate,node))))
        if not any(isinstance(item,PropertyType)for item in types):return None
        if not (member.dynamic_slot or all(isinstance(item,PropertyType)for item in kinds)):
            raise ClassUnsupported(node,'this class slot mixes a property descriptor with ordinary values; per-value descriptor replacement and instance dictionary fallback are not implemented',types=(('class slot',shape(value)),),proof='fixed property data-descriptor precedence')
        return declaration,members

    def access(self,plan,node,owner,environment,slot='fget',value=None,*,base_member=None):
        from .native_classes import Cell,shape,ClassUnsupported,InstanceType

        self.accesses.pop((plan.index,id(node),slot),None)
        if base_member is None:
            found=self.property_member(plan,node,owner)
        else:
            found=self.model.classes[shape(owner).name],(base_member,)
        if found is None:return None
        declaration,members=found
        member=members[0]
        from .native_aot_callables import analyze_values,function_kind
        from .call_semantics import CallArguments,Argument
        from .native_guard_flow import AnalysisPending
        result=self.model.cell(plan,node,identity=('property_access',slot));callbacks={}
        arguments=[owner]+([]if value is None else[value])
        index={'fget':0,'fset':1,'fdel':2}[slot]
        kinds=tuple(dict.fromkeys(kind for item in members for kind in alternatives(shape(self.model.class_namespaces.field(item,node)))))
        ordinary=tuple(kind for kind in kinds if not isinstance(kind,PropertyType))
        if None in ordinary and not self.model.final:raise AnalysisPending()
        from .native_class_inheritance import _ancestors
        from .native_named_tuple_descriptors import FieldDescriptor
        for kind in ordinary:
            descriptor=function_kind(kind) or isinstance(kind,FieldDescriptor)
            if isinstance(kind,InstanceType):
                owner_class=self.model.classes[kind.name]
                descriptor=any('__get__' in ancestor.methods for ancestor in (owner_class,*_ancestors(owner_class)))
            if descriptor:
                raise ClassUnsupported(node,'this mutable property slot can expose a non-property descriptor; invoking its binding protocol is not implemented for this fallback',proof='non-property descriptor after property replacement')
        if slot=='fget':
            for kind in ordinary:
                self.model.namespace.contribute(result,self.model.cell_for_kind(kind),node,force=True)
            field=declaration.fields.get(member.name)
            if (ordinary or member.optional_slot) and field is not None and field.written:
                self.model.namespace.contribute(result,field.cell,node,force=True)
        elif slot=='fset' and (ordinary or member.optional_slot):
            field=self.model.field(declaration,member.name,node,writing=True,property_fallback=True)
            self.model.contribute(field,value,node)
        for kind in kinds:
            if not isinstance(kind,PropertyType):continue
            source=kind.record.fields[index]
            if shape(source)is None:
                if not self.model.final:raise AnalysisPending()
                raise ClassUnsupported(node,'property '+slot+' payload remains unresolved',proof='resolved property callback payload')
            choices=[item for item in alternatives(shape(source))if item!='none']
            if not choices:
                self.model.contribute(result,Cell(EMPTY),node)
                continue
            source=Cell('union',tuple(self.model.cell_for_kind(item)for item in choices))if len(choices)>1 else self.model.cell_for_kind(choices[0])
            callback=analyze_values(self.model.callable_cells,plan,node,source,
                CallArguments(tuple(Argument(node)for _ in arguments),()),arguments,[],environment,
                identity=('property_callback',slot,kind.record.index))
            callbacks[kind]=callback
            if not self.model.namespace.contribute(result,callback.result,node,force=True):self.model.contribute(result,callback.result,node)
        self.accesses[plan.index,id(node),slot]=Access(members,self.model.flow_copy(owner),callbacks,result)
        if slot=='fget':return self.model.remember(plan,node,result)
        self.model.remember(plan,node,value if value is not None else Cell('none'))
        return result

    def emit_access(self,emitter,node,owner,slot='fget',value=None,wanted=None):
        from .native_classes import Expression,shape
        from .native_module_linking import ClassReferenceType
        from .native_aot_callables import emit_values
        from .native_unions import project
        from .native import _string
        site=self.accesses.get((emitter.plan.index,id(node),slot))
        if site is None:return None
        member=site.members[0];context=emitter.fresh()
        declaration=self.model.classes[owner.kind.name]
        namespaces=self.model.class_namespaces
        setup='let '+context+'={'+owner.code+'.borrow().class_definition.clone()};'
        reference=Expression(context,ClassReferenceType(declaration.index))
        raw=shape(site.result)
        wanted=(wanted or emitter.kind(node))if slot=='fget'else'none'
        index={'fget':0,'fset':1,'fdel':2}[slot]
        noun={'fget':'getter','fset':'setter','fdel':'deleter'}[slot]
        arguments=[Expression('('+owner.code+').clone()',owner.kind)]+([]if value is None else[value])

        def getter_name(kind,code):
            from .native_aot_callables import function_kind
            from .native_callable_carriers import dispatch
            from .native_bound_methods import BoundMethodTarget
            plans=self.model.callable_cells.plans
            def target_name(target,payload):
                if isinstance(target,BoundMethodTarget):target=target.definition
                definition=plans.get(target)
                name=getattr(definition.node,'name','<lambda>') if definition is not None else getattr(target,'name',None)
                return 'None' if name is None else 'Some('+_string(name)+')'
            return dispatch(emitter,kind,code,target_name,borrow=True) if function_kind(kind) else 'None'

        def property_branch(kind,code):
            getter=Expression('('+code+').'+slot+'.clone()',shape(kind.record.fields[index]))
            def callback_branch(source,payload):
                if source=='none':
                    suffix=' of '+repr(declaration.node.name)+' object has no '+noun
                    default=project(shape(kind.record.fields[0]),'('+code+').fget',getter_name)
                    name=emitter.fresh()
                    message=('{let '+name+'=('+code+').name.borrow();match '+name+'.as_deref().or_else(||'+default+')'
                             '{Some(name)=>format!('
                             +_string("AttributeError: property '{}'"+suffix)+',name),None=>'
                             +_string('AttributeError: property'+suffix)+'.to_owned()}}')
                    return emitter.at('Err::<'+emitter.rust_type(wanted)+',String>('+message+')',node)
                callback=site.callbacks[kind]
                result=emit_values(emitter,node,callback,Expression('('+payload+').clone()',source),arguments,[],raw)
                if slot!='fget':return '{'+result.code+';()}'
                return emitter.coerce(result,wanted,node)
            return project(getter.kind,getter.code,callback_branch)
        if not member.dynamic_slot:
            descriptor=namespaces.emit_get(emitter,node,reference,member,instance=True,owner=declaration)
            before,descriptor=emitter.capture(descriptor)
            return Expression('{'+setup+before+project(descriptor.kind,descriptor.code,property_branch)+'}',wanted)

        field=declaration.fields.get(member.name)
        field_index=list(declaration.fields).index(member.name) if field is not None and field.written else None
        missing=_string("AttributeError: '"+declaration.node.name+"' object has no attribute '"+member.name+"'")
        failure=emitter.at('Err::<'+emitter.rust_type(wanted)+',String>('+missing+'.to_owned())',node)

        def ordinary_lookup(fallback):
            if field_index is None:return fallback
            if slot=='fset':
                from .native_copy_scalar_fields import store
                return '{'+store(self.model,declaration,owner.code,field_index,emitter.coerce(value,shape(field.cell),node))+'()}'
            if slot=='fdel':
                from .native_class_deletion import remove_slot
                return remove_slot(emitter,node,owner,declaration,field_index)
            from .native_copy_scalar_fields import load
            current=emitter.fresh()
            loaded=load(self.model,declaration,owner.code,field_index)
            result=emitter.coerce(Expression('value',shape(field.cell)),wanted,node)
            return f'{{let {current}={{{loaded}}};match {current}{{Some(value)=>{result},None=>{fallback}}}}}'

        def read_branch(kind,code):
            if isinstance(kind,PropertyType):return property_branch(kind,code)
            fallback=emitter.coerce(Expression('('+code+').clone()',kind),wanted,node) if slot=='fget' else failure
            return ordinary_lookup(fallback)

        result=ordinary_lookup(failure) if member.optional_slot else failure
        for candidate in reversed(site.members):
            current=emitter.fresh()
            stored=shape(self.model.namespace.cells[candidate.key])
            selected=project(stored,current,read_branch)
            result=f'match {namespaces.read_slot(reference,candidate)}{{Some({current})=>{selected},None=>{{{result}}}}}'
        return Expression('{'+setup+result+'}',wanted)

    def captured_store(self,plan,node,value,environment):
        site=self.accesses.get((plan.index,id(node),'fget'))
        if site is None:return False
        self.access(plan,node,site.owner,environment,'fset',value)
        return True

    def final_names(self,owner):
        scope=self.model.unit.scope_for(owner.node).ordinal;names={}
        rows=sorted((row for row in self.model.unit.bindings if row.owner==scope and row.role in {'definition','store','delete'}),key=lambda row:row.node)
        for row in rows:
            if row.role=='delete':names.pop(row.name,None)
            else:names.setdefault(row.name,None)
        return tuple(names)

    def emit_publication(self,emitter,owner):
        from .native_classes import shape
        from .native_unions import project
        from .native import _string
        code=''
        for name in self.final_names(owner):
            member=emitter.model.class_namespaces.lookup(owner,name)
            if member is None:continue
            if member.key not in emitter.model.namespace.active:continue
            stored=shape(emitter.model.namespace.cells[member.key])
            if not any(isinstance(kind,PropertyType)for kind in alternatives(stored)):continue
            scope=self.model.unit.scope_for(owner.node).ordinal
            owners=self.model.namespace.owners
            for child in ast.walk(owner.node):
                if not isinstance(child,ast.NamedExpr):continue
                binding=owners.get(self.model.unit.ordinal(child.target))
                if binding is not None and binding.owner==scope:
                    from .native_classes import ClassUnsupported
                    raise ClassUnsupported(child,'property __set_name__ needs the runtime insertion order of class assignment-expression bindings; that class publication order adapter is not implemented',proof='property class namespace insertion order')
            index=emitter.model.namespace.index(member.key);temporary=emitter.fresh()
            branch=lambda kind,value:'{*('+value+').name.borrow_mut()=Some('+_string(name)+'.to_owned());}'if isinstance(kind,PropertyType)else'()'
            code+='if let Some('+temporary+')={class_scope.globals.borrow().value_'+str(index)+'.clone()}{'+project(stored,temporary,branch)+'}'
        return code

    def validate(self):
        from .native_classes import ClassUnsupported,shape
        def visit(kind,path):
            if isinstance(kind,PropertyType):
                if kind.record.index in path:
                    raise ClassUnsupported(kind.record.node,'recursive property payload ownership needs a cycle-aware descriptor collector; this native property carrier requires a finite ownership layout',proof='acyclic property payload ownership')
                for child in kind._native_owned_kinds:visit(child,path|{kind.record.index})
            else:
                from .native_class_identity_demand import children
                for child in children(kind):
                    if child is not None:visit(child,path)
        for record in self.records:
            for value in record.fields:
                if shape(value)is None:raise ClassUnsupported(record.node,'property payload kind remains unresolved',proof='finite property payload storage')
                self.model.storage(value,record.node)
            visit(record.kind,set())

    def add_lifetime_edges(self,edges,targets):
        from .native_classes import shape
        if not hasattr(self.model,'class_namespaces'):return
        for owner in self.model.classes.values():
            key=('property_class_reference',owner.index)
            edges[key]=set()
            for (index,name),member in self.model.class_namespaces.members.items():
                if index!=owner.index or member.key not in self.model.namespace.active:continue
                kind=shape(self.model.namespace.cells[member.key])
                # A retained class reference can reach descriptors through
                # containers or instance-valued class data as well as a direct
                # property slot. Keep the entire actual class-data edge.
                edges[key].update(targets(kind))
            if('object',self.model.class_key(owner))in edges:
                edges['object',self.model.class_key(owner)].add(key)

    def runtime(self,emitter):
        from .native_classes import shape
        result=[]
        for record in self.records:
            fields=','.join(name+':'+emitter.rust_type(shape(value))for name,value in zip(('fget','fset','fdel','doc'),record.fields))
            result.append('struct ClassProperty_'+str(record.index)+'{'+fields+',name:RefCell<Option<String>>}')
        return '\n'.join(result)


def registry(model):
    if not hasattr(model,'properties'):model.properties=Properties(model)
    return model.properties


def bind(arguments,keywords,default):
    fields=('fget','fset','fdel','doc')
    count=len(arguments)+len(keywords)
    if count>4:return None,'TypeError: property() takes at most 4 arguments ('+str(count)+' given)'
    supplied=dict(keywords)
    for index,name in enumerate(fields[:len(arguments)]):
        if name in supplied:return None,'TypeError: argument for property() given by name ('+repr(name)+') and position ('+str(index+1)+')'
    result=dict(zip(fields,arguments))
    for name,value in keywords:
        if name not in fields:return None,'TypeError: property() got an unexpected keyword argument '+repr(name)
        result[name]=value
    return tuple(result.get(name,default)for name in fields),None


def analyze_constructor(model,plan,node,arguments,keywords,*,identity=None):
    from .native_classes import Cell
    values,error=bind(arguments,keywords,Cell('none'))
    if error:return model.cell(plan,node,EMPTY)
    return model.remember(plan,node,registry(model).construct(plan,node,values,identity))


def emit_constructor(emitter,node,arguments,keywords,wanted,*,identity=None):
    from .native_classes import Expression
    values,error=bind(arguments,list(keywords.items()),Expression('()','none'))
    if error:
        from .native import _string
        return Expression(emitter.at('Err::<'+emitter.rust_type(wanted)+',String>('+_string(error)+'.to_owned())',node),wanted)
    value=registry(emitter.model).emit_construct(emitter,node,values,identity)
    return Expression(emitter.coerce(value,wanted,node),wanted)


def snapshot(model):return model.properties.snapshot()if hasattr(model,'properties')else()
def validate(model):
    if hasattr(model,'properties'):model.properties.validate()
def runtime(model,emitter):return model.properties.runtime(emitter)if hasattr(model,'properties')else''


def requires_frames(analysis):
    from .references import BuiltinIdentity
    return any(BuiltinIdentity('property')in call.identity.alternatives for facts in analysis.scopes.values()for call in facts.calls.values())


def captured_store(model,plan,node,value,environment):
    return hasattr(model,'properties')and model.properties.captured_store(plan,node,value,environment)


def metadata_guard(node,kind,operation='reading'):
    if any(isinstance(branch,PropertyType)for branch in alternatives(kind)):
        from .native_classes import ClassUnsupported
        raise ClassUnsupported(node,operation+' property descriptor metadata '+repr(node.attr)+' requires its metadata/update-object protocol; that property metadata operation is not implemented',types=(('receiver',kind),),proof='property object metadata and update methods')


def comparison(operator,left,right):
    if isinstance(left.kind,PropertyType)and isinstance(right.kind,PropertyType):
        if isinstance(operator,(ast.Eq,ast.NotEq,ast.Is,ast.IsNot)):
            equal='(Rc::as_ptr(&('+left.code+'))as usize)==(Rc::as_ptr(&('+right.code+'))as usize)'
            return '!('+equal+')'if isinstance(operator,(ast.NotEq,ast.IsNot))else equal
    return None
