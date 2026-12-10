"""Argument Clinic's signed-size conversion for builtin index values."""


def ssize_index(emitter, node, value):
    from .native_class_builtins import _type_name
    from .native_classes import Expression
    from .native_unions import project

    def convert(kind, code):
        selected = Expression(code, kind)
        if kind in {'int', 'bool', 'int_bool'}:
            number = emitter.number(selected)
            wide = f'({number}).to_i128()' if emitter.model.integer == 'bigint' else f'Some(({number}) as i128)'
            return emitter.at(
                wide + '.and_then(|value|isize::try_from(value).ok())'
                '.ok_or_else(||"OverflowError: Python int too large to convert to C ssize_t".to_owned())',
                node,
            )
        name = _type_name(emitter, selected, node)
        return emitter.at(
            f'Err::<isize,String>(format!("TypeError: \'{{}}\' object cannot be interpreted as an integer",{name}))',
            node,
        )

    return project(value.kind, value.code, convert)
