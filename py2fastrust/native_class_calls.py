"""Choose native Rust calls from the resolved Python call graph.

Recursive components and longer chains keep the typed compiled-future call
stack. Small acyclic chains use Result-returning Rust functions. The logical
Python depth and exception frames remain shared between both representations.
"""
from collections import deque


MAX_NATIVE_CALL_DEPTH = 32


def _heights(plans,children,leaves,weights):
    parents={index:set() for index in plans}
    for parent,targets in children.items():
        if parent in leaves:continue
        for child in targets:
            parents.setdefault(child,set()).add(parent)
    # Callees outside the reachable plan set keep their caller unresolved, as
    # in the original classification.
    remaining={index:(0 if index in leaves else len(targets))for index,targets in children.items()}
    ready=deque(index for index,count in remaining.items() if count==0)
    heights={}
    while ready:
        index=ready.popleft()
        heights[index]=1 if index in leaves else weights.get(index,1)+max((heights[child] for child in children[index]),default=0)
        for parent in parents[index]:
            remaining[parent]-=1
            if remaining[parent]==0:ready.append(parent)
    return heights


def _cycles(plans,children):
    """Strongly connected components with a cycle (iterative Tarjan)."""
    index_of={};low={};on_stack=set();stack=[];counter=0;result=[]
    for root in plans:
        if root in index_of:continue
        work=[(root,iter(sorted(children[root])))]
        index_of[root]=low[root]=counter;counter+=1;stack.append(root);on_stack.add(root)
        while work:
            node,iterator=work[-1]
            advanced=False
            for child in iterator:
                if child not in plans:continue
                if child not in index_of:
                    index_of[child]=low[child]=counter;counter+=1;stack.append(child);on_stack.add(child)
                    work.append((child,iter(sorted(children[child]))));advanced=True;break
                if child in on_stack:low[node]=min(low[node],index_of[child])
            if advanced:continue
            work.pop()
            if work:low[work[-1][0]]=min(low[work[-1][0]],low[node])
            if low[node]==index_of[node]:
                component=[]
                while True:
                    member=stack.pop();on_stack.discard(member);component.append(member)
                    if member==node:break
                if len(component)>1 or node in children[node]:result.append(frozenset(component))
    return result


def _hybrid_candidate(model,plan):
    import ast
    return (isinstance(plan.node,ast.FunctionDef)and plan.node.name!='__init__'and plan is not model.module and getattr(plan,'class_body',None)is None
            and not getattr(plan,'_native_retained_expression',False)and not getattr(plan,'_native_atexit_callback',False)
            and not any(isinstance(node,(ast.Yield,ast.YieldFrom,ast.Await))for node in ast.walk(plan.node)))


def _bounded_generator_cycles(model, plans, children, components):
    """A once-created retained generator's running guard bounds a source call cycle."""
    import ast

    tree = getattr(getattr(model,'unit',None),'tree',None)
    if not isinstance(tree,ast.Module):
        return {}
    once = {id(node.value) for node in tree.body if isinstance(node,(ast.Assign,ast.AnnAssign))}
    bounded = {}
    for component in components:
        candidates = [index for index in component if getattr(plans[index],'_native_retained_expression',False)]
        if len(candidates)!=1:
            continue
        guarded = candidates[0]
        expression = plans[guarded].retained_expression
        if expression.parent is not model.module or id(expression.node) not in once:
            continue
        other = component - {guarded}
        if _cycles(other,{index:children[index]&other for index in other}):
            continue
        # A call chain can visit the remaining DAG before the guarded cursor
        # starts and once again inside its body. Reentry cannot run that body.
        bounded[component] = 2*len(other)+1
    return bounded


def classify(model):
    plans={plan.index:plan for plan in model.plans if plan.reachable}
    children={index:set(model.call_edges.get(index,())) for index in plans}
    cyclic=_cycles(plans,children)
    bounded=_bounded_generator_cycles(model,plans,children,cyclic)
    weights={}
    height_edges=dict(children)
    for component,weight in bounded.items():
        outside=set().union(*(children[index]-component for index in component))
        for index in component:
            height_edges[index]=outside
            weights[index]=weight
    # Recursive components run as direct Rust calls with a heap-future
    # fallback; plans that typed heap continuations select keep that ABI.
    components=[component for component in cyclic if component not in bounded
                if all(_hybrid_candidate(model,plans[index])for index in component)]
    while True:
        hybrid=frozenset().union(*components)if components else frozenset()
        heights=_heights(plans,height_edges,hybrid,weights)
        synchronous={index for index,height in heights.items()if height<=MAX_NATIVE_CALL_DEPTH and index not in hybrid}
        kept=[component for component in components
              if all(child in synchronous or child in hybrid for index in component for child in children[index]if child in plans)]
        if len(kept)==len(components):break
        components=kept
    model.native_call_heights=heights
    model.hybrid_calls=hybrid
    model.synchronous_calls=frozenset(synchronous)
    acyclic={}
    def closed(index):
        if index not in acyclic:
            acyclic[index]=False
            acyclic[index]=(index in synchronous and all(child in plans and closed(child)for child in children[index]))
        return acyclic[index]
    model.acyclic_calls=frozenset(index for index in synchronous if closed(index))
    # Calls into these add only a bounded number of frames above their caller,
    # so they skip the logical-depth counter (RecursionError may fire a few
    # frames later than in CPython) without risking the native stack. A program
    # that may lower the recursion limit keeps exact guards everywhere.
    model.depth_free_calls=(frozenset(index for index in model.acyclic_calls
                                      if heights.get(index,MAX_NATIVE_CALL_DEPTH+1)<=MAX_NATIVE_CALL_DEPTH
                                      and _hybrid_candidate(model,plans[index]))
                            if not _lowered_limit(model)else frozenset())


def _lowered_limit(model):
    """Whether some sys.setrecursionlimit call may set a limit below the default."""
    import ast
    # Linked programs share one combined unit, so its tree covers every module.
    tree=getattr(getattr(model,'unit',None),'tree',None)
    if tree is None:return True
    calls={id(node.func):node for node in ast.walk(tree)if isinstance(node,ast.Call)}
    for node in ast.walk(tree):
        name=(node.attr if isinstance(node,ast.Attribute)else node.id if isinstance(node,ast.Name)else None)
        if name!='setrecursionlimit':continue
        call=calls.get(id(node))
        if call is None or len(call.args)!=1 or call.keywords:return True
        value=_constant_int(call.args[0])
        if value is None or value<1000:return True
    return False


def _constant_int(node):
    """Integer literals combined with + - * ** (e.g. ``10 ** 6``)."""
    import ast,operator
    if isinstance(node,ast.Constant)and type(node.value)is int:return node.value
    if isinstance(node,ast.BinOp):
        left,right=_constant_int(node.left),_constant_int(node.right)
        if left is None or right is None:return None
        if isinstance(node.op,ast.Pow):return left**right if 0<=right<=64 and abs(left)<=10**6 else None
        operation={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul}.get(type(node.op))
        return None if operation is None else operation(left,right)
    return None


def small_acyclic(model,plan):
    """A short loop-free body whose calls never recurse: worth inlining into callers.

    Rust then schedules its loads together with the caller's; the attribute is
    only a code-generation hint and changes no behavior.
    """
    import ast
    if plan is None or plan.index not in getattr(model,'acyclic_calls',()):return False
    if not isinstance(plan.node,ast.FunctionDef)or plan is model.module:return False
    nodes=list(model.value_classes.own_nodes(plan))
    return len(nodes)<=128 and not any(isinstance(node,(ast.For,ast.While,ast.ListComp,ast.SetComp,ast.DictComp,ast.GeneratorExp))for node in nodes)


def synchronous(model,plan):
    return plan is None or plan.index in model.synchronous_calls


def body_synchronous(model,plan):
    """Whether the body being emitted for ``plan`` is a Result function (not a future)."""
    if plan is not None and plan.index in getattr(model,'hybrid_calls',()):
        return getattr(model,'hybrid_async_body',None)!=plan.index
    return synchronous(model,plan)


def entry_result(model,plan):
    """Physical Result ABI is separate from source no-suspension ownership."""
    if getattr(plan,'_native_retained_expression',False):
        return model.retained_generators.synchronous(plan.retained_expression)
    from .native_typed_continuations import entry_result as continuation_entry
    if plan is not None and plan.index in getattr(model,'hybrid_calls',()):
        # The hybrid entry is a Result function; its compiled future body is
        # generated separately while hybrid_async_body names that plan.
        return getattr(model,'hybrid_async_body',None)!=plan.index
    return synchronous(model,plan)or continuation_entry(model,plan)


def call(emitter,invocation,callee,node,*,propagate=True):
    from .native_typed_continuations import assert_source_call_lowered
    assert_source_call_lowered(emitter,callee)
    if getattr(emitter,'iterator_callback_context',None)is not None:
        if not propagate:return None
        from .native_iterator_stop_policy import callback_call
        return callback_call(emitter,invocation,callee,node)
    from .native import _string
    mode=entry_result(emitter.model,callee)
    if callee is not None and getattr(emitter.model,'hybrid_async_body',None)is not None and callee.index in emitter.model.hybrid_calls:
        # Inside a hybrid future body, recursive calls stay compiled futures
        # so deep recursion keeps its frames on the heap.
        mode=False
    suffix='?'if propagate else''
    if mode:
        if callee is not None and callee.index in getattr(emitter.model,'depth_free_calls',()):
            return (f"({invocation}).map_err(|mut error|{{error.frames.push(({node.lineno},{emitter.location_code()}));error}})"
                    +suffix)
        return (f"class_sync_call(&class_scope,||{invocation},"
                f"{node.lineno},{emitter.location_code()})"+suffix)
    if entry_result(emitter.model,emitter.plan):
        raise RuntimeError("a synchronous native function has an unrecorded asynchronous callee")
    return (f"class_call(class_scope.clone(),{invocation},"
            f"{node.lineno},{emitter.location_code()}).await"+suffix)


def runtime(source,model):
    from .native_typed_continuations import selected as continuation_selected
    # Hybrid members selected by typed continuations use that ABI and need no futures.
    futures=[plan for plan in model.plans if plan.reachable and plan.index in getattr(model,'hybrid_calls',())
             and not continuation_selected(model,plan)]
    if all(entry_result(model,plan) for plan in model.plans if plan.reachable)and not futures:
        source=source.replace("struct ClassControl { child: Option<ClassTask>, depth: usize, limit: usize }",
                              "struct ClassControl { depth: usize, limit: usize }")
        source=source.replace("ClassControl{child:None,depth:0,limit:1000}",
                              "ClassControl{depth:0,limit:1000}")
        # The unreachable future executor still references the removed field;
        # discard those complete Rust items before ordinary reachability pruning.
        from .rust_pruning import _lex,_parse
        tokens,comments,pairs=_lex(source)
        excluded={"ClassFuture","ClassTask","ClassNoop","ClassCall","class_call","class_execute","class_execute_nested",
                  "class_hybrid_direct"}
        async_imports={"Future","Pin","Arc","Context","Poll","Wake","Waker"}
        source="\n".join(source[item.start:item.end] for item in _parse(source,tokens,comments,pairs)
                         if item.name not in excluded and item.owner not in {"ClassNoop","ClassCall"}
                         and not (item.kind=="macro"and"CLASS_HYBRID_BASE"in source[item.start:item.end])
                         and not (item.kind=="use"and item.references & async_imports))
    return source
