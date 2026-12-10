"""Lazy annotation dictionaries for a closed module-level function identity."""

import ast
from dataclasses import dataclass
import __future__


@dataclass
class AnnotationRecord:
    definition: int
    fields: object
    entries: tuple
    strings: bool

    @property
    def cache(self):
        return f'CLASS_ANNOTATIONS_{self.definition}'


def annotations(node):
    if not isinstance(node,ast.FunctionDef):return ()
    args = node.args
    parameters = (*args.posonlyargs,*args.args,args.vararg,*args.kwonlyargs,args.kwarg)
    values = tuple((arg.arg,arg.annotation) for arg in parameters if arg is not None and arg.annotation is not None)
    return values if node.returns is None else (*values,('return',node.returns))


def analyze(model, plan, node, receiver_kind, environment):
    from .native_aot_callables import function_kind
    from .native_classes import Cell, ClassUnsupported, Environment
    if node.attr != '__annotations__' or not function_kind(receiver_kind):return None
    from .native_functools_wraps import metadata_kind
    if any(metadata_kind(model, definition) is not None for definition in receiver_kind.definitions):
        raise ClassUnsupported(node, 'annotations copied by functools.wraps require retaining the wrapped lazy annotation function',
                               proof='wrapped function annotation context and identity')
    if receiver_kind.builtins or receiver_kind.members or receiver_kind.methods or len(receiver_kind.definitions)!=1:
        return None
    definition = receiver_kind.definitions[0]
    owner = model.callable_cells.plans[definition]
    unit = owner.source_unit or model.unit
    if owner.module_name != plan.module_name or owner.node not in unit.tree.body:
        raise ClassUnsupported(node, 'lazy annotations need their defining module and a uniquely published '
                               'function object; this annotation context needs a retained lexical cache',
                               proof='native function annotation cache identity')
    records = model.__dict__.setdefault('native_function_annotations',{})
    record = records.get(definition)
    if record is None:
        fields = model.mappings.record(owner,owner.node,'dict','annotations')
        model.mappings.contribute_key(fields,Cell('str'),node)
        record = records[definition] = AnnotationRecord(definition,fields,annotations(owner.node),
                                                        bool(unit.future_flags & __future__.annotations.compiler_flag))
    if record.entries and not record.strings and plan.node is not unit.tree:
        raise ClassUnsupported(node,'evaluating function annotations from another function needs access '
                               'to the defining module without the reader\'s local bindings',
                               proof='native function annotation defining scope')
    active = model.__dict__.setdefault('native_annotating_functions',set())
    if definition in active:
        raise ClassUnsupported(node,'recursive evaluation of function annotations needs a retained annotation call frame',
                               proof='acyclic native annotation evaluation')
    inside = Environment(environment)
    active.add(definition)
    try:
        for _, expression in record.entries:
            value = Cell('str') if record.strings else model.expression(plan,expression,inside)
            model.contribute(record.fields.value,value,expression)
    finally:
        active.remove(definition)
    model.replace_environment(environment,model.join(environment,inside,node,'annotation_cache'))
    model.__dict__.setdefault('native_annotation_reads',{})[(plan.index,id(node))] = record
    return model.cell(plan,node,record.fields.kind)


def emit(emitter,node):
    from .native import _string
    from .native_classes import Expression
    record = getattr(emitter.model,'native_annotation_reads',{}).get((emitter.plan.index,id(node)))
    if record is None:return None
    before, function = emitter.capture(emitter.expression(node.value))
    owner, cached = emitter.fresh(), emitter.fresh()
    kind = record.fields.kind
    mappings=emitter.model.mappings
    record.fields.emitted = True
    setup = 'let '+owner+'='+mappings._new(emitter,record.fields)+';'
    target = Expression(owner,kind)
    for label, expression in record.entries:
        key = Expression('NativeText::from('+_string(label)+')','str')
        value = (Expression('NativeText::from('+_string(ast.unparse(expression))+')','str') if record.strings
                 else emitter.expression(expression))
        binding, value = emitter.capture(value)
        setup += binding + mappings._set(emitter,node,target,key,value)
    code = ('{'+before+'let _='+function.code+';let '+cached+'='+record.cache+'.with(|cache|cache.borrow().clone());'
            +'if let Some(value)='+cached+'{value}else{'+setup+record.cache+'.with(|cache|*cache.borrow_mut()=Some('+
            owner+'.clone()));'+owner+'}}')
    return Expression(emitter.coerce(Expression(code,kind),emitter.kind(node),node),emitter.kind(node))


def runtime(model, emitter):
    fields = ('static '+record.cache+':RefCell<Option<'+emitter.rust_type(record.fields.kind)
              +'>>=const{RefCell::new(None)};' for record in getattr(model,'native_function_annotations',{}).values()
              if record.fields.emitted)
    declarations=''.join(fields)
    return 'thread_local!{'+declarations+'}' if declarations else ''
