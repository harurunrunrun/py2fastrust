"""Borrow closed instance parameters used only for Copy scalar field loads.

The source proof uses official binding owners. A separate physical Rust ABI
pass preserves every original argument capture and only borrows the existing
actual argument at its final synchronous invocation.
"""
import ast


class Registry:
    def __init__(self, model):
        from .native_classes import InstanceType, shape
        from .native_class_calls import synchronous
        from .native_value_classes import selected, borrowed_self
        self.parameters = {}
        self.plain = set()
        self.applied = {}
        self.reasons = {}
        if model.unit is None:
            return
        nodes = {model.unit.ordinal(node): node for node in model.iter_nodes()}
        parents = {id(child): node for node in model.iter_nodes() for child in ast.iter_child_nodes(node)}
        bindings = list(model.iter_bindings())
        plain_candidates = []
        for plan in model.plans:
            if not plan.reachable or not synchronous(model, plan):
                if plan.reachable and plan.index in getattr(model, 'hybrid_calls', ()):
                    self.collect_plain(model, plan, plain_candidates)
                continue
            if getattr(plan,'source_generator',None)is not None:
                continue
            scope = model.lexical.scope(plan)
            declared = {binding.name: binding for binding in bindings
                        if binding.owner == scope and binding.scope == scope and binding.role == 'parameter'}
            for position, name in enumerate(plan.runtime_parameters):
                kind = shape(plan.arguments[name])
                if not isinstance(kind, InstanceType) or kind.name not in model.classes:
                    continue
                owner = model.classes[kind.name]
                shared = False
                if not selected(model, owner):
                    from .native_copy_scalar_fields import selected as copy_selected
                    from .native_namespace_read_places import lifetime_closed
                    shared = (copy_selected(model, owner) and lifetime_closed(model)
                              and not ((owner.node.bases or getattr(owner,'subclassed',False)) or owner.node.keywords
                                       or owner.node.decorator_list or owner.node.type_params)
                              and not any(method in owner.methods for method in
                                  ('__new__', '__del__', '__setattr__', '__delattr__',
                                   '__getattribute__', '__getattr__')))
                if not selected(model, owner) and not shared:
                    plain_candidates.append((plan, position, name, kind, owner))
                    continue
                if borrowed_self(model, plan, name, kind):
                    continue
                binding = declared.get(name)
                key = plan.index, position
                if binding is None:
                    self.reasons[key] = 'parameter has no exact official binding'
                    continue
                stored = model.namespace.local_kind(plan, name)
                if stored is not None and stored != kind:
                    self.reasons[key] = 'parameter shares a changing or alternative local schema'
                    continue
                uses = [value for value in bindings if value.owner == binding.owner
                        and value.name == binding.name and value is not binding]
                allowed = bool(uses)
                for use in uses:
                    node = nodes.get(use.node)
                    parent = parents.get(id(node))
                    if (use.scope != binding.owner or use.role != 'load'
                            or not isinstance(node, ast.Name) or not isinstance(node.ctx, ast.Load)
                            or model.lexical.field_for(node) is not None
                            or model.namespace.owns(plan, node)
                            or not isinstance(parent, ast.Attribute) or parent.value is not node
                            or not isinstance(parent.ctx, ast.Load)
                            or model.resolved_name(plan, parent) not in owner.fields):
                        allowed = False
                        break
                    cell = model.records.get((plan.index, id(node)))
                    # This exact official parameter binding cannot change
                    # type: every use above is a field load and no store or
                    # capture is admitted. Unreached source branches need no
                    # fabricated expression record to inherit that invariant.
                    if cell is not None and shape(cell) != kind:
                        allowed = False
                        break
                if not allowed:
                    self.reasons[key] = 'parameter is rebound, captured, passed, returned, observed or used beyond a plain scalar field load'
                    continue
                self.parameters[key] = owner.index
        self.prove_plain(model, plain_candidates, nodes, parents, bindings)

    @staticmethod
    def collect_plain(model, plan, candidates):
        from .native_classes import InstanceType, shape
        for position, name in enumerate(plan.runtime_parameters):
            kind = shape(plan.arguments[name])
            if isinstance(kind, InstanceType) and kind.name in model.classes:
                candidates.append((plan, position, name, kind, model.classes[kind.name]))

    def prove_plain(self, model, candidates, nodes, parents, bindings):
        """Borrow ordinary shared-object parameters used only for field reads and
        as receivers of methods whose own receiver is borrowed.

        The caller keeps its owned handle for the whole synchronous call, so a
        borrowed parameter that is never stored, returned, captured or passed
        elsewhere observes the same object with the same lifetime.
        """
        from .native_classes import shape
        if getattr(model, 'gc_classes', ()):
            return
        pending = {}
        for plan, position, name, kind, owner in candidates:
            if ((owner.node.bases or getattr(owner, 'subclassed', False)) or owner.node.keywords
                    or owner.node.decorator_list or owner.node.type_params
                    or any(method in owner.methods for method in
                           ('__new__', '__del__', '__setattr__', '__delattr__', '__getattribute__', '__getattr__'))):
                continue
            if (getattr(plan, 'source_generator', None) is not None
                    or not isinstance(plan.node, ast.FunctionDef) or plan.node.decorator_list):
                continue
            scope = model.lexical.scope(plan)
            binding = next((value for value in bindings if value.owner == scope and value.scope == scope
                            and value.role == 'parameter' and value.name == name), None)
            if binding is None:
                continue
            stored = model.namespace.local_kind(plan, name)
            if stored is not None and stored != kind:
                continue
            uses = [value for value in bindings if value.owner == binding.owner
                    and value.name == binding.name and value is not binding]
            needs, allowed = set(), bool(uses)
            for use in uses:
                node = nodes.get(use.node)
                parent = parents.get(id(node))
                if (use.scope != binding.owner or use.role != 'load'
                        or not isinstance(node, ast.Name) or not isinstance(node.ctx, ast.Load)
                        or model.lexical.field_for(node) is not None or model.namespace.owns(plan, node)
                        or not isinstance(parent, ast.Attribute) or parent.value is not node
                        or not isinstance(parent.ctx, ast.Load)):
                    allowed = False
                    break
                cell = model.records.get((plan.index, id(node)))
                if cell is not None and shape(cell) != kind:
                    allowed = False
                    break
                attribute = model.resolved_name(plan, parent)
                if attribute in owner.fields:
                    continue
                method = owner.methods.get(attribute)
                call = parents.get(id(parent))
                if (method is None or method.node.decorator_list or not isinstance(call, ast.Call)
                        or call.func is not parent or not method.runtime_parameters):
                    allowed = False
                    break
                needs.add((method.index, 0))
            if allowed:
                pending[(plan.index, position)] = (owner.index, needs)
        # Keep only parameters whose receiver dependencies are borrowed too.
        while True:
            dropped = {key for key, (_, needs) in pending.items() if not needs <= pending.keys()}
            if not dropped:
                break
            for key in dropped:
                del pending[key]
        for key, (owner, _) in pending.items():
            self.parameters[key] = owner
            self.plain.add(key)


def prepare(model):
    model.value_parameter_borrows = Registry(model)


def _split(tokens, pairs, opening, *, types):
    """Split a compiler-owned parameter/call group; unknown arities stay owned."""
    from .rust_pruning import _group_end
    closing = pairs[opening]
    spans = []
    first = opening + 1
    cursor = first
    while cursor < closing:
        text = tokens[cursor].text
        if text in {'(', '[', '{'}:
            cursor = pairs[cursor] + 1
            continue
        if text == '<' and (types or cursor >= 2 and
                            tokens[cursor-1].text == ':' and tokens[cursor-2].text == ':'):
            cursor = _group_end(tokens, cursor)
            continue
        if not types and text == '|':
            return None
        if text == ',':
            if first == cursor:
                return None
            spans.append((first, cursor))
            first = cursor + 1
        cursor += 1
    if first < closing:
        spans.append((first, closing))
    return spans


def apply(source, model, *, registry_name="value_parameter_borrows"):
    from .rust_pruning import _lex, _parse, _Unsupported
    registry = getattr(model, registry_name, None)
    if registry is None or not registry.parameters:
        return source
    registry.applied.clear()
    try:
        tokens, comments, pairs = _lex(source)
        items = _parse(source, tokens, comments, pairs)
        functions = {item.name: item for item in items if item.kind == 'fn'}
        token_positions = {token.start: i for i, token in enumerate(tokens)}
        nominal = {item.name for item in items if item.kind in {'struct', 'enum', 'type', 'union'}}
        dropping = set()
        for owner in set(registry.parameters.values()):
            aliases = {owner if isinstance(owner,str) else f'ClassHandle_{owner}'}
            while True:
                found = set(aliases)
                for item in items:
                    if item.kind != 'type':
                        continue
                    if item.name in aliases:
                        found.update(item.references & nominal)
                    if item.references & aliases:
                        found.add(item.name)
                if found == aliases:
                    break
                aliases = found
            if any(item.kind == 'impl' and item.trait and item.owner in aliases
                   and 'Drop' in item.references for item in items):
                dropping.add(owner)
        wanted = {}
        from .native_source_symbols import function_plans
        variants = {}
        for symbol, plan in function_plans(model).items():
            variants.setdefault(plan.index, []).append(symbol)
        for (plan, position), owner in registry.parameters.items():
            # Keep the existing standalone physical-pass contract: its
            # registry already certifies ordinary source function parameters.
            wanted.setdefault(f'class_function_{plan}', {})[f'class_argument_{position}'] = owner
            if (plan, position) in getattr(registry, 'plain', ()):
                # Hybrid recursion bodies are emitted as an entry plus a direct body.
                wanted.setdefault(f'class_function_{plan}_direct', {})[f'class_argument_{position}'] = owner
            for symbol in variants.get(plan, ()):
                wanted.setdefault(symbol, {})[f'class_argument_{position}'] = owner
        definitions = {}
        wrappers = {}
        annotation_types = {}
        for i, token in enumerate(tokens[:-1]):
            if token.text not in wanted or not i or tokens[i-1].text != 'fn':
                continue
            item = functions.get(token.text)
            if item is None or tokens[i+1].text != '(':
                continue
            first = token_positions.get(item.start)
            if first is None or any(part.text in {'async', 'const', 'unsafe', 'extern'}
                                    for part in tokens[first:i]):
                continue
            opening = i+1
            spans = _split(tokens, pairs, opening, types=True)
            cursor = pairs[opening]+1
            while cursor < len(tokens) and tokens[cursor].start < item.end and tokens[cursor].text != '{':
                cursor += 1
            if cursor >= len(tokens) or tokens[cursor].text != '{':
                continue
            body, end = cursor, pairs[cursor]
            if not spans or 'ClassResult' not in {part.text for part in tokens[pairs[opening]+1:body]}:
                continue
            if any(part.text in {'move', 'async'} for part in tokens[body+1:end]):
                continue
            candidates = {}
            for physical, (first, stop) in enumerate(spans):
                if tokens[first].text not in wanted[token.text]:
                    continue
                argument = tokens[first].text
                owner = wanted[token.text][argument]
                if owner in dropping:
                    continue
                handle = owner if isinstance(owner,str) else f'ClassHandle_{owner}'
                if [part.text for part in tokens[first:stop]] != [argument, ':', handle]:
                    continue
                occurrences = [j for j in range(body+1, end) if tokens[j].text == argument]
                if len(occurrences) == 2 and token.text + '_direct' in wanted:
                    # Hybrid recursion entry: the direct body borrows, the heap
                    # fallback future keeps an owned clone.
                    direct, fallback = occurrences
                    if (tokens[direct-1].text in {',', '('} and tokens[fallback-1].text in {',', '('}
                            and any(tokens[k].text == token.text + '_direct' for k in range(body+1, direct))
                            and any(tokens[k].text == token.text + '_async' for k in range(direct, fallback))):
                        wrappers.setdefault(token.text, (len(spans), {}))[1][physical] = (first+2, fallback)
                    continue
                if len(occurrences) != 1:
                    continue
                j = occurrences[0]
                if ([part.text for part in tokens[j-3:j]] != ['=', 'Some', '(']
                        or [part.text for part in tokens[j+1:j+3]] != [')', ';']):
                    continue
                slot = tokens[j-4].text
                declarations = [k for k in range(body+1, end-10)
                                if [part.text for part in tokens[k:k+11]] ==
                                ['let', 'mut', slot, ':', 'Option', '<', handle, '>', '=', 'None', ';']]
                if len(declarations) != 1:
                    continue
                candidates[physical] = (first+2, declarations[0]+6, argument)
                # Fix the slot read type so `&(read?)` coerces the borrowed handle.
                annotation_types[token.text] = annotation_types.get(token.text, {})
                for k in range(body+1, end-4):
                    if (tokens[k].text == 'native_at' and tokens[k+1].text == '('
                            and [part.text for part in tokens[k+2:k+6]] == [slot, '.', 'clone', '(']):
                        annotation_types[token.text][k] = '::<&' + handle + '>'
                        if tokens[k-1].text == '(' and tokens[k-2].text == '&':
                            # `&(read?)` reborrows the referenced handle explicitly.
                            annotation_types[token.text][-k] = '*'
            if candidates:
                definitions[token.text] = (len(spans), candidates)
        for name, (arity, positions) in wrappers.items():
            direct = definitions.get(name + '_direct')
            if direct is not None and direct[0] == arity and set(positions) == set(direct[1]):
                definitions[name] = (arity, {physical: (parameter, None, fallback)
                                             for physical, (parameter, fallback) in positions.items()})
            elif direct is not None:
                # Without a matching entry the direct body must keep owned arguments.
                del definitions[name + '_direct']
        # Borrowed receivers of plain classes flow between methods, so their
        # rewrite is all or nothing: every certified entry and direct body.
        plain_symbols = set()
        for plan, position in getattr(registry, 'plain', ()):
            plain_symbols.add(f'class_function_{plan}')
            if f'class_function_{plan}_direct' in functions:
                plain_symbols.add(f'class_function_{plan}_direct')
        if plain_symbols and not plain_symbols <= definitions.keys():
            for name in plain_symbols:
                definitions.pop(name, None)
        escaped = {token.text for i, token in enumerate(tokens[:-1])
                   if token.text in definitions and tokens[i+1].text != '('}
        calls = {name: [] for name in definitions if name not in escaped}
        invalid = set()
        for i, token in enumerate(tokens[:-1]):
            if token.text not in calls or tokens[i+1].text != '(' or i and tokens[i-1].text == 'fn':
                continue
            spans = _split(tokens, pairs, i+1, types=False)
            if spans is None or len(spans) != definitions[token.text][0]:
                invalid.add(token.text)
            else:
                calls[token.text].append(spans)
        if plain_symbols & (escaped | invalid):
            for name in plain_symbols:
                calls.pop(name, None)
        edits = []
        for name, invocations in calls.items():
            if name in invalid or not invocations:
                continue
            candidates = definitions[name][1]
            for parameter, local, argument in candidates.values():
                if local is None:
                    # Wrapper: borrow the parameter, clone it for the fallback future.
                    edits.extend(((tokens[parameter].start, tokens[parameter].start, '&'),
                                  (tokens[argument].end, tokens[argument].end, '.clone()')))
                    continue
                edits.extend(((tokens[parameter].start, tokens[parameter].start, '&'),
                              (tokens[local].start, tokens[local].start, '&')))
            for spans in invocations:
                for position in candidates:
                    first, stop = spans[position]
                    edits.extend(((tokens[first].start, tokens[first].start, '&('),
                                  (tokens[stop].start, tokens[stop].start, ')')))
            for k, text in annotation_types.get(name, {}).items():
                if k < 0:
                    edits.append((tokens[-k].start, tokens[-k].start, text))
                else:
                    edits.append((tokens[k].end, tokens[k].end, text))
            registry.applied[name] = tuple(record[2] if record[1] is not None else tokens[record[2]].text
                                           for record in candidates.values())
        for first, stop, replacement in sorted(edits, reverse=True):
            source = source[:first] + replacement + source[stop:]
        return source
    except _Unsupported:
        # This is an optimization capability guard; the original typed native
        # ABI and source behavior remain intact on an unknown Rust shape.
        return source
