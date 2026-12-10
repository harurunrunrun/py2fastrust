"""Native membership through the original source slot or iterator."""
import ast
from .call_semantics import Argument,CallArguments


def _analyze_iteration(operators, plan, node, index, first, second, environment):
    from .native_classes import Cell, ClassUnsupported, Environment, InstanceType, shape
    from .native_class_identity_demand import observe_implicit
    from .native_float_identity import require
    from .native_source_iteration import has_protocol
    from .native_source_lengths import analyze_truth
    from .native_types import EmptyType, alternatives

    model = operators.model
    a, b = shape(first), shape(second)
    if not has_protocol(model, b):
        raise ClassUnsupported(node, 'source membership needs __contains__, a registered __iter__ cursor or the sequence __getitem__ fallback',
                               types=(('container', b),), proof='source membership fallback protocol')
    identity = ('source_contains_iterator', index, a, b)
    registry = model.iterators
    cursor = registry.source(plan, node, second, environment=environment, protocol_identity=identity)
    inside = Environment(environment)
    item = registry.demand(plan, node, Cell(cursor), inside)
    if not isinstance(shape(item), EmptyType):
        require(model, plan, node, ('scalar_identity', identity), item, first)
        instances = set(alternatives(shape(item))) & set(alternatives(a))
        observe_implicit(model, plan, node, identity, [kind for kind in instances if isinstance(kind, InstanceType)],
                         'iterator membership skips equality for identical source objects')
        result = operators.comparison(plan, node, identity, ast.Eq(), item, first, inside, canonical_slots=True)
        if result is not None:
            analyze_truth(model, plan, node, result, inside, identity=identity)
    model.replace_environment(environment, model.join(environment, inside, node, 'source_contains_iterator'))
    model.exceptions.require(node)
    return cursor, identity


def _equal(emitter, node, identity, item, needle):
    from .native_classes import Expression, InstanceType
    from .native_float_identity import scalar_comparison
    from .native_unions import project
    from .native_value_classes import identity_equal

    def compare(a_kind, a, b_kind, b):
        left = Expression(f'({a}).clone()', a_kind)
        right = Expression(f'({b}).clone()', b_kind)
        scalar = scalar_comparison(emitter, ast.Eq(), left, right, node, identity=True)
        if scalar is not None:return scalar
        result = emitter.model.operators.emit_comparison(emitter, node, identity, ast.Eq(), left, right)
        if result is None:result = Expression(emitter.comparison_builtin(ast.Eq(), left, right, node), 'bool')
        setup, result = emitter.capture(result)
        check = '{' + setup + emitter.truth(result, node, identity=identity) + '}'
        if isinstance(a_kind, InstanceType) and a_kind == b_kind:
            check = '(' + identity_equal(emitter.model, a_kind, left.code, right.code) + '||' + check + ')'
        return check

    return project(item.kind, item.code, lambda a_kind, a:
                   project(needle.kind, needle.code, lambda b_kind, b:compare(a_kind, a, b_kind, b)))


def _emit_iteration(emitter, node, operator, first, second, iteration):
    from .native_classes import Expression
    from .native_class_calls import entry_result
    from .native_source_lengths import _suppressed
    from .native_types import EmptyType
    from .native import _string

    cursor_kind, identity = iteration
    registry = emitter.model.iterators
    cursor, item = emitter.fresh(), emitter.fresh()
    constructed = registry.construct(emitter, node, second, kind=cursor_kind, protocol_identity=identity)
    result_type = emitter.rust_type(cursor_kind)
    result = f'Ok::<{result_type},NativeError>({constructed.code})'
    acquisition = '(||{' + result + '})()' if entry_result(emitter.model, emitter.plan) else '(async{' + result + '}).await'
    name = emitter.model.classes[second.kind.name].node.name
    message = _string('TypeError: argument of type ' + repr(name) + ' is not a container or iterable')
    replacement = emitter.at(f'Err::<{result_type},String>({message}.to_owned())', node)
    setup = (f'let {cursor}=match {acquisition}{{Ok(value)=>value,'
             f'Err(error)if {_suppressed(emitter.model, ("TypeError",))}=>{replacement},'
             'Err(error)=>return Err(error)};')
    pulled = registry.pull(emitter, node, Expression(cursor, cursor_kind))
    found = isinstance(operator, ast.In)
    loop = f'loop{{let Some({item})=({pulled.code})else{{break {str(not found).lower()};}};'
    if isinstance(pulled.kind, EmptyType):
        loop += f'match {item}{{}}'
    else:
        equal = _equal(emitter, node, identity, Expression(item, pulled.kind), first)
        loop += f'if {equal}{{break {str(found).lower()};}}'
    return '{' + setup + loop + '}}'


def analyze(operators,plan,node,index,operator,left,right,environment):
    if not isinstance(operator,(ast.In,ast.NotIn)):return None
    from .native_classes import Cell,ClassUnsupported,InstanceType,shape
    from .native_types import alternatives
    if not any(isinstance(kind,InstanceType)for kind in alternatives(shape(right))):return None
    from .native_class_operators import BinarySite,Branch,Phase
    from .native_union_sequences import branches
    from .native_aot_callables import analyze_values
    model=operators.model;key=plan.index,id(node),index
    site=operators.comparison_sites.setdefault(key,BinarySite(model.cell(plan,node,identity=('source_contains',index)),operator))
    site.source_contains=True;site.branches={}
    model.contribute(site.result,Cell('bool'),node)
    for first in branches(left):
        for second in branches(right):
            a,b=shape(first),shape(second);branch=Branch(first,second);site.branches[a,b]=branch
            if not isinstance(b,InstanceType):
                branch.fallback='builtin';branch.complete=True;continue
            namespace=model.class_namespaces
            from .native_source_lengths import member as source_member
            member=source_member(model,b,('__contains__',),node)
            if member is None:
                branch.iteration = _analyze_iteration(operators, plan, node, index, first, second, environment)
                branch.complete = True
                continue
            namespace.observe_method(member,node)
            callback=analyze_values(model.callable_cells,plan,node,namespace.field(member,node),
                CallArguments((Argument(node),Argument(node)),()),[second,first],[],environment,
                identity=('source_contains',index,a,b))
            branch.phases.append(Phase(member,True,callback))
            from .native_source_lengths import analyze_truth
            analyze_truth(model,plan,node,callback.result,environment,identity=('source_contains_truth',index,a,b))
            branch.complete=shape(callback.result)is not None
            model.exceptions.require(node)
    return site.result


def emit(operators,emitter,node,index,operator,left,right):
    site=operators.comparison_sites.get((emitter.plan.index,id(node),index))
    if site is None or not getattr(site,'source_contains',False):return None
    from .native_classes import Expression,ClassUnsupported,InstanceType,shape
    from .native_module_linking import ClassReferenceType
    from .native_class_binding_contexts import CapturedClassContext
    from .native_aot_callables import emit_values
    from .native_builtin_singletons import NOT_IMPLEMENTED
    from .native_unions import project,union_kind
    def pair(first,second):
        branch=site.branches[first.kind,second.kind]
        if not branch.complete:
            raise ClassUnsupported(node,'source __contains__ result remains unresolved after callback analysis',proof='resolved membership callback result')
        if hasattr(branch, 'iteration'):return _emit_iteration(emitter, node, operator, first, second, branch.iteration)
        if not branch.phases:return emitter.comparison_builtin(operator,first,second,node)
        phase=branch.phases[0];reference=emitter.fresh()
        setup='let '+reference+'={'+second.code+'.borrow().class_definition.clone()};'
        context=Expression(reference,ClassReferenceType(phase.member.owner.index))
        function=operators.model.class_namespaces.emit_get(emitter,node,context,phase.member)
        before,function=emitter.capture(function);setup+=before
        args=[Expression(value.code+'.clone()',value.kind)for value in (second,first)]
        returned=emit_values(emitter,node,phase.site,function,args,[],shape(phase.site.result),
            captured_class_context=CapturedClassContext(phase.member,context))
        before,returned=emitter.capture(returned);setup+=before
        def truth(kind,code):
            if kind==NOT_IMPLEMENTED:
                return emitter.at('Err::<bool,String>("TypeError: NotImplemented should not be used in a boolean context".to_owned())',node)
            try:return emitter.truth(Expression('('+code+').clone()',kind),node,identity=('source_contains_truth',index,first.kind,second.kind))
            except ClassUnsupported:
                raise ClassUnsupported(node,'source __contains__ returned a value without an implemented native truth conversion',types=(('return',kind),),proof='membership result truth conversion')from None
        result=project(returned.kind,returned.code,truth)if union_kind(returned.kind)else truth(returned.kind,returned.code)
        if isinstance(operator,ast.NotIn):result='!('+result+')'
        return '{'+setup+result+'}'
    def rhs(first):
        return project(right.kind,right.code,lambda kind,code:pair(first,Expression('('+code+').clone()',kind)))if union_kind(right.kind)else pair(first,right)
    code=project(left.kind,left.code,lambda kind,code:rhs(Expression('('+code+').clone()',kind)))if union_kind(left.kind)else rhs(left)
    return Expression(code,'bool')
