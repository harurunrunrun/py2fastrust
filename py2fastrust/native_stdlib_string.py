"""Typed string.Template and Formatter objects from the canonical module."""
import ast
from dataclasses import dataclass


@dataclass(frozen=True)
class StringFormatter:
    name: str
    _native_stored_reference = True
    _native_reference_cloneable = True

    @property
    def _native_kind_tag(self):
        return 'stdlib_string_' + self.name

    @property
    def _native_python_type_name(self):
        return self.name

    @property
    def rust(self):
        return 'Rc<NativeText>' if self.name == 'Template' else 'Rc<()>'


TEMPLATE = StringFormatter('Template')
FORMATTER = StringFormatter('Formatter')


class StringAdapter:
    NAMES = frozenset({'Template', 'Formatter'})
    TYPES = NAMES

    @staticmethod
    def analyze(model, plan, node, identity, metadata, positional, keywords, environment, *, factory):
        from .native_classes import ClassUnsupported, shape
        from .native_linked_members import MemberCall
        from .native_types import EMPTY
        if identity.name == 'Formatter':
            if positional or keywords:
                return MemberCall(factory(EMPTY), 'TypeError: Formatter() takes no arguments')
            return MemberCall(factory(FORMATTER))
        if not positional and not keywords:
            return MemberCall(factory(EMPTY), "TypeError: Template.__init__() missing 1 required positional argument: 'template'")
        if len(positional) > 1 or keywords and (len(keywords) != 1 or positional or keywords[0][0] != 'template'):
            raise ClassUnsupported(node, 'Template construction needs one template argument',
                                   proof='string.Template constructor binding')
        argument = positional[0] if positional else keywords[0][1]
        if shape(argument) not in (None, 'str'):
            raise ClassUnsupported(node, 'Template construction currently retains a builtin str pattern',
                                   types=(('template', shape(argument)),), proof='string.Template pattern type')
        return MemberCall(factory(TEMPLATE))

    @staticmethod
    def emit(emitter, node, identity, record, positional, keywords):
        from .native import _string
        from .native_class_builtins import _error
        from .native_classes import Expression, shape
        kind = shape(record.result)
        if record.error:
            return _error(emitter, node, kind, _string(record.error) + '.to_owned()')
        if kind == FORMATTER:
            return Expression('Rc::new(())', kind)
        pattern = positional[0] if positional else next(iter(keywords.values()))
        return Expression(f'Rc::new(({pattern.code}).clone())', kind)


def analyze_method(model, plan, node, receiver, arguments, keywords, environment):
    from .native_classes import ClassUnsupported, shape
    from .native_types import alternatives
    kind = shape(receiver)
    name = node.func.attr
    if kind == TEMPLATE and name in ('substitute', 'safe_substitute'):
        if arguments:
            raise ClassUnsupported(node,'Template substitution with a positional mapping needs a typed mapping lookup; explicit keywords are implemented',
                                   proof='string.Template substitution lookup')
        for keyword,value in keywords:
            if keyword is None or any(part is not None and part not in {'int','int_bool','bool','float','str','bytes','none'}
                                      for part in alternatives(shape(value))):
                raise ClassUnsupported(node,'Template substitution needs closed builtin field values or a source __str__ callback adapter',
                                       types=(('value',shape(value)),),proof='string.Template field rendering')
        model.stdlib_dollar_template_used = True
        return model.cell(plan,node,'str')
    if kind == FORMATTER and name == 'format':
        from .native_class_text_format import FormatSite, UnsupportedField, _analyze_fields, parse
        if not (arguments and node.args and isinstance(node.args[0],ast.Constant)
                and isinstance(node.args[0].value,str)):
            raise ClassUnsupported(node,'Formatter.format needs an explicit literal format string in the first positional argument',
                                   proof='string.Formatter format string binding')
        if any(isinstance(value,ast.Starred) for value in node.args) or any(key.arg is None for key in node.keywords):
            raise ClassUnsupported(node,'Formatter.format needs statically bound positional and keyword arguments',
                                   proof='string.Formatter argument expansion')
        try:
            parts = parse(node.args[0].value,len(arguments)-1,{key for key,_ in keywords})
        except UnsupportedField as error:
            raise ClassUnsupported(node,f'Formatter.format field {str(error)!r} needs attribute or subscript traversal',
                                   proof='string.Formatter field traversal') from None
        sites = model.__dict__.setdefault('text_format_sites',{})
        sites[(plan.index,id(node))] = FormatSite(parts)
        if environment is not None:
            named = dict(keywords)
            _analyze_fields(model,plan,node,parts,lambda key:arguments[key+1] if isinstance(key,int) else named[key],environment)
        return model.cell(plan,node,'str')
    return None


def emit_method(emitter, node, receiver, arguments, keywords, wanted):
    from .native import _string
    from .native_classes import Expression

    name = node.func.attr
    if receiver.kind == FORMATTER and name == 'format':
        from .native_class_text_format import emit as format_text
        rendered = format_text(emitter,node,receiver,arguments[1:],keywords,wanted)
        return Expression('{let _='+receiver.code+';'+rendered.code+'}',rendered.kind)
    if receiver.kind != TEMPLATE or name not in ('substitute','safe_substitute'):
        return None
    safe = name == 'safe_substitute'
    arms = [f'{_string(key)}=>Ok(Some({emitter.show(value,node)}))' for key,value in keywords.items()]
    parser = (f'native_dollar_substitute(({receiver.code}).as_str(),{str(safe).lower()},'
              ' |key|match key{' + ','.join([*arms,'_=>Ok(None)']) + '},'
              f'|message|native_error(message,{node.lineno},{emitter.location_code()}))')
    return Expression('NativeText::from('+parser+'?)','str')


def runtime(model, directory):
    if not getattr(model,'stdlib_dollar_template_used',False):
        return ''
    return directory.joinpath('native_dollar_template.rs').read_text(encoding='utf-8')
