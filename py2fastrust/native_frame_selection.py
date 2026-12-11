"""Deterministic native backend choice from shared lexical/call identities.

This is a capability selection before either emitter runs. Failed lowering is
never used as evidence to select another backend.
"""
import ast
from dataclasses import dataclass
from types import MappingProxyType

from .native_constraints import FunctionValue,analyze


@dataclass(frozen=True)
class FrameSelection:
    required: bool
    reasons: tuple[str,...]
    analysis: object
    recursive_definitions: frozenset[int]
    call_targets: object
    references: object=None
    # Reasons only an exemption removed; the scalar path tries first and the
    # frame path still lowers the program when that fails.
    relaxed: tuple[str,...]=()


def _cyclic_nodes(edges):
    """Iterative deterministic SCC walk; compiler depth is not source depth."""
    nodes=sorted(set(edges)|{target for targets in edges.values()for target in targets})
    visited=set();finished=[]
    for root in nodes:
        stack=[(root,False)]
        while stack:
            node,exiting=stack.pop()
            if exiting:finished.append(node);continue
            if node in visited:continue
            visited.add(node);stack.append((node,True))
            stack.extend((child,False)for child in reversed(sorted(edges.get(node,()))))
    reverse={node:set()for node in nodes}
    for source,targets in edges.items():
        for target in targets:reverse[target].add(source)
    assigned=set();recursive=set()
    for root in reversed(finished):
        if root in assigned:continue
        component=set();stack=[root]
        while stack:
            node=stack.pop()
            if node in assigned:continue
            assigned.add(node);component.add(node)
            stack.extend(reversed(sorted(reverse[node])))
        if len(component)>1 or root in edges.get(root,()):recursive.update(component)
    return frozenset(recursive)



def _definition_literal(expression):
    """Total immutable literals need no runtime definition-time capture slot."""
    literal=expression.operand if isinstance(expression,ast.UnaryOp)and isinstance(expression.op,(ast.UAdd,ast.USub))else expression
    return (isinstance(literal,ast.Constant)and type(literal.value)in {int,bool,float,complex,str,type(None)}
            and (not isinstance(expression,ast.UnaryOp)or type(literal.value)in {int,bool,float,complex}))


def _semantic_requirements(unit,analysis,targets):
    # The shared analysis supplies reached callable identities. SourceUnit's
    # official/logical scope owners distinguish real module writes from local
    # shadowing and inlined-comprehension iteration bindings.
    nodes={unit.ordinal(node):node for node in ast.walk(unit.tree)}
    reached_definitions={definition for definition,kinds in analysis.scopes if definition is not None}
    # An effect-only callee can have no recorded ScopeFacts values. Its
    # canonical CallFact identity still proves that its body is entered.
    reached_definitions.update(definition for definitions in targets.values()for definition in definitions)
    reached={0}|{unit.scope_for(nodes[definition]).ordinal for definition in reached_definitions}
    def execution_scope(scope):
        while scope is not None and unit.scopes[scope].kind=='comprehension':
            scope=unit.scopes[scope].parent
        return scope
    writes=any(binding.owner==0 and binding.role not in {'load','parameter'}
               and execution_scope(binding.scope)not in {0,None}
               and execution_scope(binding.scope)in reached for binding in unit.bindings)
    from .native_lambda_cells import inline_definitions
    inline=inline_definitions(unit,analysis)
    signatures=((unit.ordinal(node),unit.signature_for(node))for node in nodes.values()
                if id(node)in unit.function_signatures)
    defaults=any(slot.expression is not None and not _definition_literal(slot.expression)
                 and execution_scope(slot.definition_scope)in reached
                 for definition,signature in signatures if definition not in inline
                 for slot in signature.defaults)
    # Ordinary specialization retains only static callable/module references.
    # A reached source function reading actual module data needs the already
    # implemented typed namespace frame, including read-only data cells.
    bindings={binding.node:binding for binding in unit.bindings}
    stored={binding.name for binding in unit.bindings if binding.owner==0 and binding.role in {'store','delete'}}
    reads=False
    # Only operand positions see the constant as a plain value; containers,
    # callees and iterables keep the frame so their runtime TypeError survives.
    protocol_reads={id(child)for parent in ast.walk(unit.tree)for child in (
        [parent.value]if isinstance(parent,(ast.Subscript,ast.Attribute,ast.Starred,ast.YieldFrom,ast.Await))else
        [parent.func]if isinstance(parent,ast.Call)else
        [parent.iter]if isinstance(parent,(ast.For,ast.AsyncFor,ast.comprehension))else
        [item.context_expr for item in parent.items]if isinstance(parent,(ast.With,ast.AsyncWith))else
        [parent.exc,parent.cause]if isinstance(parent,ast.Raise)else [])}
    for (definition,kinds),facts in analysis.scopes.items():
        if definition is None or definition not in reached_definitions:continue
        for site,value in facts.values.items():
            binding=bindings.get(site)
            if binding is None or binding.role!='load'or binding.owner!=0 or binding.name not in stored:continue
            # A settled integer constant is a literal; its read needs no frame.
            from .native_constant_divisors import settled_module_constant
            node=nodes.get(site)
            if isinstance(node,ast.Name)and id(node)not in protocol_reads and settled_module_constant(unit,node)is not None:continue
            if value.unknown or value.unbound or not value.alternatives or any(
                    not isinstance(part,FunctionValue)and not getattr(part,'_native_reference',False)
                    for part in value.alternatives):
                reads=True;break
        if reads:break
    return (('module binding writes',)if writes else())+(('definition-time defaults',)if defaults else())+(('module data binding reads',)if reads else())


def _direct_module_writers(unit):
    """Select typed module storage before expanding symbolic container paths."""
    writers={binding.scope for binding in unit.bindings
             if binding.owner==0 and binding.scope!=0 and binding.role in {'store','delete'}}
    if not writers:return False
    from .native import _main_guard
    definitions=set()
    module_producers={}
    for binding in unit.bindings:
        if binding.owner==0 and binding.role not in {'load','parameter'}:
            module_producers.setdefault(binding.name,[]).append(binding)

    def calls(node):
        if not isinstance(node,ast.Call):return False
        if isinstance(node.func,ast.Name) and node.func.id in definitions:return True
        return any(calls(arg) for arg in node.args) or any(calls(arg.value) for arg in node.keywords)

    for statement in unit.tree.body:
        if isinstance(statement,ast.FunctionDef) and not statement.decorator_list:
            producers=module_producers.get(statement.name,())
            if len(producers)==1 and unit.scope_for(statement).ordinal in writers:
                definitions.add(statement.name)
        elif not definitions:
            continue
        elif isinstance(statement,(ast.Expr,ast.Assign,ast.AnnAssign)) and calls(statement.value):
            return True
        elif _main_guard(statement) and '__name__' not in module_producers:
            if any(isinstance(node,ast.Expr) and calls(node.value) for node in statement.body):
                return True
    return False


def select_frames(unit,*,integer="i64"):
    if any(isinstance(node,(ast.Yield,ast.YieldFrom))for node in ast.walk(unit.tree)):
        return FrameSelection(True,('source generator suspension',),None,frozenset(),MappingProxyType({}))
    if any(isinstance(node,ast.ClassDef)for node in ast.walk(unit.tree)):
        return FrameSelection(True,('class objects',),None,frozenset(),MappingProxyType({}))
    if any(isinstance(node,(ast.Try,getattr(ast,'TryStar',ast.Try)))for node in ast.walk(unit.tree)):
        return FrameSelection(True,('exception handler regions',),None,frozenset(),MappingProxyType({}))
    if _direct_module_writers(unit):
        return FrameSelection(True,('module binding writes',),None,frozenset(),MappingProxyType({}))
    from .native_undefined_names import requires_frames as undefined_name_frames
    if undefined_name_frames(unit):
        return FrameSelection(True,('runtime NameError for unbound global names',),None,frozenset(),MappingProxyType({}))
    from .native_match import requires_frames as match_frames
    if match_frames(unit):
        return FrameSelection(True,('structural pattern matching',),None,frozenset(),MappingProxyType({}))
    from .native_percent_format import requires_frames as percent_frames
    from .native_scalar_text_format import admitted as plain_percent_formats
    plain_formats=()
    if percent_frames(unit):
        if not plain_percent_formats(unit):
            return FrameSelection(True,('printf-style text formatting',),None,frozenset(),MappingProxyType({}))
        plain_formats=('printf-style text formatting',)
    from .native_stdin_iteration import requires_frames as stdin_frames
    if stdin_frames(unit):
        return FrameSelection(True,('standard input line iteration',),None,frozenset(),MappingProxyType({}))
    if any(isinstance(node,ast.FunctionDef)and node.decorator_list for node in ast.walk(unit.tree)):
        return FrameSelection(True,('decorated function wrappers',),None,frozenset(),MappingProxyType({}))
    from .native_frame_only_features import required as frame_only_feature
    feature=frame_only_feature(unit)
    if feature is not None:
        return FrameSelection(True,(feature,),None,frozenset(),MappingProxyType({}))
    analysis=analyze(unit)
    from .native_callable_iterator import requires_frames as callable_iterator_frames
    if callable_iterator_frames(analysis):
        return FrameSelection(True,('callable sentinel iterator',),analysis,frozenset(),MappingProxyType({}))
    from .native_complex_literals import requires_frames as complex_literal_frames
    if complex_literal_frames(unit,analysis):
        return FrameSelection(True,('official complex literal values',),analysis,frozenset(),MappingProxyType({}))
    from .native_list_inplace_iterables import requires_frames as inplace_list_frames
    if inplace_list_frames(unit,analysis):
        return FrameSelection(True,('builtin list in-place iterable concatenation',),analysis,frozenset(),MappingProxyType({}))
    from .native_list_extend import requires_frames as extend_requires_frames
    if extend_requires_frames(unit,analysis):
        return FrameSelection(True,('canonical list extension iterable protocols',),analysis,frozenset(),MappingProxyType({}))
    from .native_materializer_hints import requires_frames as materializer_hint_frames
    if materializer_hint_frames(analysis):
        return FrameSelection(True,('canonical range materializer length hints',),analysis,frozenset(),MappingProxyType({}))
    from .native_abrupt_values import requires_attribute_frames
    if requires_attribute_frames(unit,analysis):
        return FrameSelection(True,('uninhabited attribute receiver',),analysis,frozenset(),MappingProxyType({}))
    from .native_bytearray import requires_frames as bytearray_requires_frames
    if bytearray_requires_frames(analysis):
        return FrameSelection(True,('native mutable bytearray storage and protocols',),analysis,frozenset(),MappingProxyType({}))
    from .native_set_algebra import requires_frames as set_algebra_frames
    if set_algebra_frames(unit,analysis):
        return FrameSelection(True,('CPython-order set operators',),analysis,frozenset(),MappingProxyType({}))
    from .native_bytes_sequences import requires_frames as byte_sequence_frames
    if byte_sequence_frames(unit,analysis):
        return FrameSelection(True,('native immutable bytes operations',),analysis,frozenset(),MappingProxyType({}))
    from .native_retained_generators import requires_frames as retained_expressions
    if retained_expressions(unit,analysis):
        return FrameSelection(True,('retained original generator-expression frame',),analysis,frozenset(),MappingProxyType({}))
    from .native_callback_analysis import supplement
    analysis=supplement(unit,analysis,integer)
    from .native_float_powers import requires_frames as float_power_requires_frames
    floating_power=float_power_requires_frames(unit,analysis)
    identities={}
    for (caller,_),facts in analysis.scopes.items():
        for site,fact in facts.calls.items():
            key=(caller,site)
            identities[key]=fact.identity if key not in identities else identities[key].join(fact.identity)
    edges={};targets={}
    for (caller,site),identity in sorted(identities.items(),key=lambda item:(-1 if item[0][0]is None else item[0][0],item[0][1])):
        if identity.unknown or identity.unbound or not identity.alternatives:continue
        if not all(isinstance(value,FunctionValue)for value in identity.alternatives):continue
        definitions=frozenset(value.definition for value in identity.alternatives)
        targets[(caller,site)]=definitions
        if caller is not None:edges.setdefault(caller,set()).update(definitions)
    recursive=_cyclic_nodes(edges)
    from .native_frame_references import prove
    from .native_lexical_cells import requires_environments
    # Recursive source calls are tried on the scalar path first; frames keep
    # resumable recursion when that path cannot represent the program.
    reasons=_semantic_requirements(unit,analysis,targets)
    from .native_self_containers import proven_sites
    if proven_sites(unit,analysis):reasons+=('typed self-referential containers',)
    # The ordinary emitter has no assignment-expression bindings; keep the other reasons too.
    if any(isinstance(node,ast.NamedExpr)for node in ast.walk(unit.tree)):reasons+=('assignment expression bindings',)
    from .native_mapping_deletion import requires_frames as mapping_delete_requires_frames
    if mapping_delete_requires_frames(unit,analysis):reasons+=('native indexed deletion protocols',)
    if floating_power:reasons+=('finite real/complex floating power results',)
    from .native_mapping_method_callables import requires_frames as mapping_method_frames
    if mapping_method_frames(unit,analysis):reasons+=('captured native mapping methods',)
    from .native_unobserved_set_order import requires_frames as set_order_frames
    if set_order_frames(unit,analysis):reasons+=('certified order-unobserved set materialization',)
    from .native_set_methods import requires_frames as set_method_frames
    if set_method_frames(unit,analysis):reasons+=('canonical native set mutations',)
    from .native_cpython_set_adapters import requires_frames as cpython_set_frames
    if cpython_set_frames(unit,analysis):reasons+=('CPython-compatible native set traversal',)
    from .native_type_objects import requires_frames as type_objects_frames
    if type_objects_frames(unit,analysis):reasons+=('actual builtin class-object values',)
    from .native_bytes_constructor import requires_frames as bytes_requires_frames
    if bytes_requires_frames(analysis):reasons+=('native bytes count/conversion protocol',)
    from .native_exit import requires_frames as exit_requires_frames
    if exit_requires_frames(analysis):reasons+=('native process termination unwinding',)
    from .native_sum_binding import requires_frames as sum_requires_frames
    if sum_requires_frames(analysis):reasons+=('canonical sum binding errors',)
    from .references import BuiltinIdentity as _Builtin
    if any(_Builtin('dict')in call.identity.alternatives and(call.positional or call.keywords)
           for facts in analysis.scopes.values()for call in facts.calls.values()):
        reasons+=('dict constructor arguments',)
    from .native_constraints import Allocation as _Allocation
    def _deque_operand(facts,node):
        known=facts.values.get(unit.ordinal(node))
        return(facts.expressions.get(unit.ordinal(node))=='deque_int'or known is not None and any(
            isinstance(part,_Allocation)and part.category=='deque'for part in known.alternatives))
    if any(isinstance(node,ast.Compare)and any(isinstance(op,(ast.In,ast.NotIn))and _deque_operand(facts,right)
                                               for op,right in zip(node.ops,node.comparators))
           for node in ast.walk(unit.tree)for facts in analysis.scopes.values()):
        reasons+=('deque membership',)
    # a[0]=a[1]=v stores one value into several item/attribute targets in order.
    if any(isinstance(node,ast.Assign)and len(node.targets)>1 and any(not isinstance(target,ast.Name)for target in node.targets)
           for node in ast.walk(unit.tree)):reasons+=('chained item or attribute assignment',)
    from .native_tuple_methods import requires_frames as tuple_method_frames
    if tuple_method_frames(unit,analysis):reasons+=('tuple count/index',)
    from .native_dict_fromkeys import requires_frames as fromkeys_frames
    if fromkeys_frames(unit):reasons+=('dict.fromkeys',)
    from .native_open_stdin import requires_frames as open_stdin_frames
    if open_stdin_frames(unit):reasons+=('open(0) standard-input file',)
    from .native_list_deletion import requires_frames as list_deletion_frames
    if list_deletion_frames(unit,analysis):reasons+=('list item and slice deletion',)
    from .native_math_exports import requires_frames as math_constant_frames
    if math_constant_frames(unit):reasons+=('math module constants',)
    from .native_sum_binding import sequence_start_frames
    if sequence_start_frames(unit,analysis):reasons+=('sum with a list start',)
    from .native_float_sum import requires_frames as float_sum_frames
    if float_sum_frames(unit,analysis):reasons+=('compensated floating sum',)
    nodes={unit.ordinal(node):node for node in ast.walk(unit.tree)}
    reached={definition for definitions in targets.values()for definition in definitions}
    if any(unit.signature_for(nodes[definition]).variadic_positional for definition in reached):reasons+=("positional variadic argument packs",)
    references=prove(unit,analysis,targets)
    from .native_scalar_closures import lifted
    lifted_closures=False
    if requires_environments(unit,analysis,targets):
        # Nested functions that never escape are tried as lifted scalar
        # functions first; frames keep general closure environments.
        if lifted(unit):lifted_closures=True
        else:reasons+=('lexical closure environments',)
    from .native_class_unpacking import requires_frames as unpack_requires_frames
    if unpack_requires_frames(unit,analysis):reasons+=('extended assignment unpacking',)
    from .native_lambda_cells import requires_instances
    if requires_instances(unit,analysis,targets):reasons+=("escaping lambda instances",)
    from .native_aot_callables import requires_cells
    if requires_cells(unit,analysis,references):reasons+=("first-class AOT function references",)
    from .native_class_capabilities import shared_tuple_storage,mapping_handles
    relaxed=()
    if shared_tuple_storage(analysis,unit):reasons+=("shared mutable tuple storage",)
    elif shared_tuple_storage(analysis):relaxed+=("shared mutable tuple storage",)
    if mapping_handles(unit,analysis):reasons+=("native mapping identity/key storage",)
    from .native_class_deques import requires_frames as deque_requires_frames
    if deque_requires_frames(unit,analysis):reasons+=("shared deque identity and element storage",)
    from .native_frame_bisect import requires_keys as bisect_requires_keys
    if bisect_requires_keys(unit,analysis):reasons+=("captured bisection key callbacks",)
    from .native_class_iterators import requires_state
    if requires_state(unit,analysis,integer=integer):reasons+=("stored lazy builtin iterators",)
    from .native_starred_calls import requires_expansion
    recorded={site for facts in analysis.scopes.values()for site in facts.expressions}
    if any(site in recorded and isinstance(node,ast.Call)and any(isinstance(value,ast.Starred)for value in node.args)
           and requires_expansion(unit,analysis,node)
           for site,node in nodes.items()):reasons+=("expanded positional call arguments",)
    if any(site in recorded and isinstance(node,ast.Call)and any(keyword.arg is None for keyword in node.keywords)
           for site,node in nodes.items()):reasons+=("keyword expansion callee evaluation",)
    from .native_builtin_singletons import requires_frames as singleton_requires_frames
    if singleton_requires_frames(unit,analysis):reasons+=("canonical builtin singleton values",)
    from .native_exception_values import requires_frames as exception_requires_frames
    if exception_requires_frames(unit,analysis):reasons+=('typed builtin exception values and raise',)
    from .native_type_checks import requires_frames
    if requires_frames(analysis):reasons+=("captured builtin type predicates",)
    from .native_guard_flow import requires_frames as none_guard_requires_frames
    if none_guard_requires_frames(unit,analysis):reasons+=("concrete None conditional reachability",)
    from .native_heap_selection import requires_frames as heap_selection_requires_frames
    if heap_selection_requires_frames(analysis):reasons+=("bounded native heap selections",)
    from .native_frame_heapq import requires_shared_list_keys,requires_stream_merge
    if requires_shared_list_keys(analysis):reasons+=("shared list keys in native heaps",)
    if requires_stream_merge(analysis):reasons+=("lazy native heap merge",)
    from .native_numeric_keys import requires_frames as numeric_key_frames
    if numeric_key_frames(unit,analysis):reasons+=('exact numeric hash key protocols',)
    from .native_class_tuple_concat import requires_frames as tuple_concat_frames
    if tuple_concat_frames(unit,analysis):reasons+=('tuple concatenation and repetition',)
    from .native_frame_only_features import requires_frames as feature_frames
    if feature_frames(unit,analysis):reasons+=('integer membership in bytes',)
    from .native_float_identity import requires_frames as float_identity_frames
    if float_identity_frames(unit,analysis):reasons+=('typed float container identity',)
    from .native_float_constructor import requires_frames as float_requires_frames
    if float_requires_frames(analysis):reasons+=("captured float argument and signature protocols",)
    from .native_frame_slices import requires_frames as slice_requires_frames
    if slice_requires_frames(unit,analysis):reasons+=("finite sequence slice alternatives and bounds",)
    from .native_range_protocols import requires_index_frames
    if requires_index_frames(unit,analysis):reasons+=("retained range indexing",)
    from .native_wide_ints import requires_frames as wide_requires_frames
    if wide_requires_frames(unit,integer):reasons+=("exact integers beyond the native width",)
    from .native_loop_else import requires_frames as loop_else_requires_frames
    if loop_else_requires_frames(unit,analysis,integer=integer,literal=False):reasons+=("loop exhaustion and else control flow",)
    elif loop_else_requires_frames(unit,analysis,integer=integer):relaxed+=("literal loop exhaustion",)
    from .native_class_extrema import requires_frames as extrema_requires_frames
    if extrema_requires_frames(unit,analysis):reasons+=('captured extrema keys and defaults',)
    from .native_float_sorting import requires_frames as float_sort_frames
    if float_sort_frames(unit,analysis):reasons+=('typed Python floating stable sorting',)
    from .native_class_sorting import requires_frames as sorting_requires_frames
    if sorting_requires_frames(unit,analysis):reasons+=('direct sorted generator collection',)
    from .native_class_round import requires_frames as round_requires_frames
    if round_requires_frames(analysis):reasons+=('captured integral round protocol',)
    from .native_class_divmod import requires_frames as divmod_requires_frames
    if divmod_requires_frames(analysis):reasons+=('captured quotient/remainder builtin',)
    from .native_class_splits import requires_frames as split_requires_frames
    if split_requires_frames(unit,analysis):reasons+=('bound text/bytes split protocols',)
    from .native_class_text_ops import requires_frames as text_requires_frames
    if text_requires_frames(unit,analysis):reasons+=('bound text/bytes strip protocols',)
    from .native_text_join import requires_frames as join_requires_frames
    if join_requires_frames(unit,analysis):reasons+=('typed text/bytes join cursor and validation protocols',)
    from .native_generator_effects import requires_frames as generator_error_requires_frames
    if generator_error_requires_frames(unit,analysis):reasons+=('generator body StopIteration error boundary',)
    from .native_formatting import requires_frames as formatting_requires_frames
    from .native_formatting import requires_canonical_calls
    if requires_canonical_calls(analysis):reasons+=("typed format fields and canonical formatting calls",)
    elif formatting_requires_frames(unit,analysis):
        from .native_scalar_text_format import plain_joined
        if all(plain_joined(node)for node in ast.walk(unit.tree)if isinstance(node,ast.JoinedStr)):
            relaxed+=("typed format fields and canonical formatting calls",)
        else:reasons+=("typed format fields and canonical formatting calls",)
    from .native_character_builtins import requires_frames as character_requires_frames
    if character_requires_frames(analysis):reasons+=('character codes and integer radix output',)
    from .native_math_calls import requires_frames as math_requires_frames
    if math_requires_frames(analysis,integer):reasons+=('BigInt real-valued math representation',)
    from .native_integer_base import requires_frames as integer_base_requires_frames
    if integer_base_requires_frames(analysis):reasons+=('explicit-base captured integer conversion',)
    from .native_formal_bindings import requires_frames as formal_bindings_require_frames
    if formal_bindings_require_frames(unit,analysis):reasons+=("container formal binding changes",)
    from .native_positional_selection import requires_frames as positional_requires_frames
    if positional_requires_frames(unit,analysis):reasons+=("fixed list record positional constraints",)
    from .native_finite_list_writes import requires_frames as finite_list_writes_require_frames
    if finite_list_writes_require_frames(unit,analysis):reasons+=("finite builtin indexed assignment targets",)
    from .native_list_binding_selection import requires_frames as list_binding_requires_frames
    if list_binding_requires_frames(unit,analysis):reasons+=("distinct mutable list binding layouts",)
    from .native_finite_attributes import requires_frames as missing_attributes_require_frames
    if missing_attributes_require_frames(unit,analysis):reasons+=("closed builtin lookup and call protocols",)
    from .native_properties import requires_frames as property_requires_frames
    if property_requires_frames(analysis):reasons+=("canonical property descriptors",)
    from .native_owned_matrix_places import requires_frames as matrix_requires_frames
    if matrix_requires_frames(unit,analysis):reasons+=("private recursive vector matrix places",)
    if not reasons:references=None
    relaxed+=plain_formats
    if recursive:relaxed+=('recursive source calls',)
    if lifted_closures:relaxed+=('lexical closure environments',)
    return FrameSelection(bool(reasons),reasons,analysis,recursive,MappingProxyType(targets),references,relaxed)
