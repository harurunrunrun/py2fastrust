"""Allocation-site layouts for plain source classes with sealed receivers."""
import ast
from collections import defaultdict
from dataclasses import replace


MAX_SITES = 8
REFLECTION_NAMES = frozenset({'globals', 'locals', 'getattr', 'setattr', 'delattr', 'vars',
                              'eval', 'exec', 'compile', '__class__', 'super'})
REFLECTION_ATTRIBUTES = REFLECTION_NAMES | {
    '__dict__', '__globals__', '__getattribute__', '__getattr__', '__setattr__', '__delattr__',
    'f_globals', 'f_locals', 'tb_frame', 'gi_frame', 'currentframe', '_getframe', 'modules',
}


class Layouts:
    def __init__(self, model):
        self.model = model
        self.sites = {}
        self.proofs = {}
        self.nodes = {model.unit.ordinal(node): node for node in model.iter_nodes()}
        self.parents = {id(child): node for node in self.nodes.values() for child in ast.iter_child_nodes(node)}
        self.bindings = defaultdict(list)
        self.bindings_by_node = {}
        for row in model.iter_bindings():
            self.bindings[row.owner, row.name].append(row)
            self.bindings_by_node[row.node] = row
        unit = model.unit
        self.main_scope = unit.module_roots[unit.main.name] if hasattr(unit, 'main') else unit.scopes[0].ordinal
        self.reflective = bool(getattr(unit, 'exec_units', ())) or any(
            (isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id in REFLECTION_NAMES)
            or (isinstance(node, ast.Attribute) and node.attr in REFLECTION_ATTRIBUTES)
            or (isinstance(node, ast.alias) and node.name in REFLECTION_ATTRIBUTES | {'__main__'})
            or (isinstance(node, ast.ImportFrom) and node.module == '__main__')
            for node in self.nodes.values()
        )

    def _binding(self, node):
        return self.bindings_by_node.get(self.model.unit.ordinal(node))

    def _receiver_use(self, node, methods):
        attribute = self.parents.get(id(node))
        if not isinstance(attribute, ast.Attribute) or attribute.value is not node:
            return False
        name = self.model.unit.name_for(attribute)
        if name not in methods:
            return not attribute.attr.startswith('__')
        call = self.parents.get(id(attribute))
        return isinstance(call, ast.Call) and call.func is attribute and not (
            any(isinstance(argument, ast.Starred) for argument in call.args)
            or any(keyword.arg is None for keyword in call.keywords)
        )

    def _only_receiver(self, binding, methods):
        if binding is None:
            return False
        for row in self.bindings[binding.owner, binding.name]:
            if row.node == binding.node and row.role == binding.role:
                continue
            if row.role != 'load' or row.scope != binding.scope:
                return False
            load = self.nodes.get(row.node)
            if load is None or not self._receiver_use(load, methods):
                return False
        return True

    def _plain_class(self, owner):
        if (owner.node not in owner.source_unit.tree.body or owner.node.bases or owner.subclassed
                or owner.node.decorator_list or owner.node.keywords or owner.node.type_params):
            return False
        if '__init__' not in owner.methods or any(
                name.startswith('__') and name != '__init__' for name in owner.methods):
            return False
        for member in owner.node.body:
            if isinstance(member, ast.Expr) and isinstance(member.value, ast.Constant) and isinstance(member.value.value, str):
                continue
            if not isinstance(member, ast.FunctionDef):
                return False
        for method in owner.methods.values():
            if (method.node.decorator_list or method.node.type_params or method.defaults
                    or method.signature.variadic_positional or method.signature.variadic_keyword
                    or not method.parameters):
                return False
            if any(isinstance(child, (ast.Lambda, ast.GeneratorExp, ast.ClassDef, ast.AsyncFunctionDef,
                                      ast.Yield, ast.YieldFrom, ast.Nonlocal))
                   or isinstance(child, ast.FunctionDef) and child is not method.node
                   for child in ast.walk(method.node)):
                return False
            arg = (method.node.args.posonlyargs + method.node.args.args)[0]
            if not self._only_receiver(self._binding(arg), owner.methods):
                return False
        return True

    def _constructor_sites(self, owner, binding):
        if self.reflective or not self._plain_class(owner):
            return frozenset()
        rows = self.bindings[binding.owner, binding.name]
        definitions = [row for row in rows if row.role != 'load']
        if len(definitions) != 1 or definitions[0].role not in {'definition', 'import'}:
            return frozenset()
        sites = []
        for row in rows:
            if row.role != 'load':
                continue
            read = self.nodes.get(row.node)
            call = self.parents.get(id(read))
            if (not isinstance(call, ast.Call) or call.func is not read
                    or any(isinstance(argument, ast.Starred) for argument in call.args)
                    or any(keyword.arg is None for keyword in call.keywords)):
                return frozenset()
            store = self.parents.get(id(call))
            if not isinstance(store, ast.Assign) or len(store.targets) != 1 or not isinstance(store.targets[0], ast.Name):
                return frozenset()
            target = self._binding(store.targets[0])
            if target is None or target.owner != target.scope:
                return frozenset()
            scope = self.model.unit.scopes[target.scope]
            # Other source modules can export their globals through attributes
            # and from-imports without producing an ordinary lexical load.
            if scope.kind != 'function' and target.scope != self.main_scope:
                return frozenset()
            if not self._only_receiver(target, owner.methods):
                return frozenset()
            sites.append(id(call))
        return frozenset(sites) if 2 <= len(sites) <= MAX_SITES else frozenset()

    def select(self, plan, node, owner):
        if not isinstance(node.func, ast.Name):
            return owner
        binding = self._binding(node.func)
        if binding is None:
            return owner
        proof = owner.index, binding.owner, binding.name
        if proof not in self.proofs:
            self.proofs[proof] = self._constructor_sites(owner, binding)
        if id(node) not in self.proofs[proof]:
            return owner
        key = owner.index, plan.index, id(node)
        if key in self.sites:
            return self.sites[key]

        from .native_classes import Cell, ClassPlan, merge
        from .native_lexical_cells import own_return_values

        model = self.model
        index = len(model.classes)
        name = f'{model.class_key(owner)}\0layout:{index}'
        variant = ClassPlan(owner.node, index, canonical_name=name,
                            source_unit=owner.source_unit, module_name=owner.module_name)
        variant.layout_source = owner
        model.classes[name] = variant
        for attribute, method in owner.methods.items():
            specialized = replace(
                method, index=len(model.plans), owner=variant,
                arguments={parameter: Cell() for parameter in method.arguments},
                result=Cell(), locals={}, declared=set(method.declared),
            )
            merge(specialized.arguments[method.parameters[0]], Cell('object', (name,)), method.node)
            if not any(value is not None and not (isinstance(value, ast.Constant) and value.value is None)
                       for value in own_return_values(model.unit, method.node)):
                merge(specialized.result, Cell('none'), method.node)
            variant.methods[attribute] = specialized
            model.plans.append(specialized)
        self.sites[key] = variant
        return variant


def select(model, plan, node, owner):
    if (model.unit is None or not isinstance(node.func, ast.Name) or owner.node.bases
            or owner.subclassed or owner.node.decorator_list):
        return owner
    if not hasattr(model, 'class_layout_specializations'):
        model.class_layout_specializations = Layouts(model)
    return model.class_layout_specializations.select(plan, node, owner)



def selected(model, plan, node, owner):
    layouts = getattr(model, 'class_layout_specializations', None)
    return owner if layouts is None else layouts.sites.get((owner.index, plan.index, id(node)), owner)
