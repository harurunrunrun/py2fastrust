"""Normalize borrowed tuple probes to the stored dictionary key layout."""

from .native_key_types import canonical_tuple
from .native_types import TupleType, TupleSequenceType, tuple_field


def tuple_query(value, wanted, canonical_type, temporary, query, *, fixed_array=False):
    from .native import _Expression

    actual = value.kind
    result_type = canonical_type(wanted)
    absent = 'None::<' + result_type + '>'
    if not isinstance(actual, (TupleType, TupleSequenceType)):
        return absent

    if isinstance(wanted, TupleSequenceType) and isinstance(actual, TupleSequenceType):
        item, values = temporary(), temporary()
        converted = query(_Expression(f'(*{item})', actual.element, owned=False), wanted.element)
        return (f'(||->Option<{result_type}>{{let mut {values}=Vec::new();'
                f'for {item} in ({value.code}).iter(){{{values}.push(({converted})?);}}Some({values})}})()')

    guard = ''
    if isinstance(actual, TupleType):
        if isinstance(wanted, TupleType) and len(actual.fields) != len(wanted.fields):
            return absent
        members = [_Expression(tuple_field(value.code, index), kind, owned=False)
                   for index, kind in enumerate(actual.fields)]
    else:
        guard = f'if ({value.code}).len()!={len(wanted.fields)}{{return None;}}'
        members = [_Expression(f'({value.code}).as_slice()[{index}]', actual.element, owned=False)
                   for index in range(len(wanted.fields))]
    targets = wanted.fields if isinstance(wanted, TupleType) else (wanted.element,) * len(members)
    fields = [temporary() for _ in members]
    captures = ''.join(f'let {name}=({query(member, target)})?;'
                       for name, member, target in zip(fields, members, targets))
    if isinstance(wanted, TupleType):
        result = canonical_tuple(fields)
    elif fixed_array:
        result_type = f'[{canonical_type(wanted.element)};{len(fields)}]'
        result = '[' + ','.join(fields) + ']'
    else:
        result = 'vec![' + ','.join(fields) + ']'
    return f'(||->Option<{result_type}>{{{guard}{captures}Some({result})}})()'
