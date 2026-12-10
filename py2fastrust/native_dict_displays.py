"""Ordered dictionary display entries and unpacking over native dict storage."""
from .native_types import alternatives


# CPython's 30-entry operand stack guideline leaves room for 15 pairs.
STACK_PAIRS=15


def analyze(mappings,plan,node,record,environment):
    from .native_class_mappings import mapping_kind
    from .native_classes import ClassUnsupported,shape
    model=mappings.model
    for key,value in zip(node.keys,node.values):
        if key is not None:
            label=model.expression(plan,key,environment)
            item=model.expression(plan,value,environment)
            mappings.contribute_key(record,label,key)
            model.contribute(record.value,item,value)
            continue
        from .native_mapping_proxy import backing_cell
        source=shape(backing_cell(model,model.expression(plan,value,environment),value))
        if source is None and not model.final:continue
        for kind in alternatives(source):
            if not mapping_kind(kind) or kind.record.flavor!='dict':
                raise ClassUnsupported(value,'dictionary ** expansion needs a typed ordinary dictionary; '
                                       'this source uses an unimplemented mapping-key or item lookup protocol',
                                       types=(('source',kind),),proof='ordinary dictionary unpacking')
            mappings.contribute_key(record,kind.record.key,value)
            model.contribute(record.value,kind.record.value,value)


def _sections(node):
    """Use the same explicit-entry chunks as CPython's dictionary code generator."""
    entries=[]
    for key,value in zip(node.keys,node.values):
        if key is None:
            if entries:yield entries
            yield value
            entries=[]
        else:
            entries.append((key,value))
            # The compiler checks the previous run before adding this pair.
            if len(entries)==STACK_PAIRS+2:
                yield entries
                entries=[]
    if entries:yield entries


def emit(mappings,emitter,node,wanted):
    from .native_classes import Expression

    sections=iter(_sections(node))
    first=next(sections)
    owner=Expression(emitter.fresh(),wanted)
    count=len(first) if isinstance(first,list) and len(first)<=STACK_PAIRS else 0
    code=f'let {owner.code}='+mappings._new(emitter,wanted.record,count=count)+';'

    def insert(entries,destination):
        lines=[]
        for key,value in entries:
            before,label=emitter.capture(emitter.expression(key))
            setup,item=emitter.capture(emitter.expression(value))
            lines.append(before+setup+mappings._set(emitter,node,destination,label,item))
        return ''.join(lines)

    def expand(section):
        if not isinstance(section,list):
            setup,source=emitter.capture(emitter.expression(section))
            from .native_mapping_proxy import backing
            return setup+mappings.copy_mapping_entries(emitter,section,owner,backing(emitter,source,section))
        if not mappings.views.positions_enabled():
            return insert(section,owner)
        temporary=Expression(emitter.fresh(),wanted)
        count=len(section) if len(section)<=STACK_PAIRS else 0
        setup=f'let {temporary.code}='+mappings._new(emitter,wanted.record,count=count)+';'
        return setup+insert(section,temporary)+mappings.copy_mapping_entries(emitter,node,owner,temporary)

    code+=insert(first,owner) if isinstance(first,list) else expand(first)
    for section in sections:code+=expand(section)
    return Expression('{'+code+owner.code+'}',wanted)
