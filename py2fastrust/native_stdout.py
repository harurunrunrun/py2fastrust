"""Emit one canonical TextIOWrapper stdout write."""


def append(emitter, node, text, *, output='native_output', literal=None, stdout=True):
    plain = f'{output}.push_str({text});'
    if not stdout:return plain
    if getattr(getattr(emitter,'model',None),'native_binary_stdout',False):
        return emitter.at(f'native_write_output(&mut {output},{text})', node) + ';'
    if isinstance(literal, str):
        if '\r' not in literal and '\n' not in literal:return plain
        return plain + emitter.at(f'native_flush_terminal_output(&mut {output})', node) + ';'
    return emitter.at(f'native_write_output(&mut {output},{text})', node) + ';'
