"""CPython sample counts use exact cumulative ranks over a typed sequence."""
from .native_types import EmptyType,ListType,TupleType,TupleSequenceType,alternatives


def analyze(model,node,counts):
    from .native_classes import ClassUnsupported,shape
    for kind in alternatives(shape(counts)):
        if kind in {None,'none'}:continue
        if isinstance(kind,TupleType):
            items=kind.fields
        elif isinstance(kind,(ListType,TupleSequenceType)):
            items=(kind.element,)
        else:
            raise ClassUnsupported(node,'random.sample counts need a typed list or tuple of integers',
                                   types=(('counts',kind),),proof='ordered integral sample counts')
        for item in items:
            for part in alternatives(item):
                if part is None and not model.final or isinstance(part,EmptyType):continue
                if part not in {'bool','int','int_bool'}:
                    raise ClassUnsupported(node,'random.sample counts of this type require its Python accumulation protocol',
                                           types=(('count element',part),),proof='integral cumulative sample counts')
        model.native_random_counts_required=True


def emit(emitter,node,counts,length,selection):
    from .native_classes import Expression
    from .native_unions import project
    def number(kind,code):
        if isinstance(kind,EmptyType):return 'native_empty::<NativeInt>('+code+')'
        return emitter.number(Expression(code,kind))
    def branch(kind,code):
        if kind=='none':return selection(length,None)
        setup=''
        if isinstance(kind,TupleType):
            values=(number(field,f'({code}).{index}.clone()') for index,field in enumerate(kind.fields))
            iterator='['+','.join(values)+']'
        else:
            owner,item=emitter.fresh(),emitter.fresh()
            view=f'({code}).borrow()' if isinstance(kind,ListType) else f'({code}).as_slice()'
            setup=f'let {owner}={view};'
            iterator=f'{owner}.iter().map(|{item}|'+number(kind.element,item+'.clone()')+')'
        prefix,total=emitter.fresh(),emitter.fresh()
        prepared=emitter.at(f'class_random_sample_counts({iterator},{length})',node)
        return '{'+setup+f'let ({prefix},{total})={prepared};'+selection(total,prefix)+'}'
    return project(counts.kind,counts.code,branch)


RUST=r'''
fn class_random_sample_counts(values:impl IntoIterator<Item=NativeInt>,length:usize)->Result<(Vec<Int>,usize),String>{
    let mut prefix=Vec::new();
    let mut total=Int::exact_small(0);
    for value in values{
        total=total.exact_add(&class_random_from_native(&value));
        prefix.try_reserve(1).map_err(|_|"MemoryError".to_owned())?;
        prefix.push(total.clone());
    }
    if prefix.len()!=length{return Err("ValueError: The number of counts does not match the population".to_owned());}
    prefix.pop();
    if total.is_negative(){return Err("ValueError: Counts must be non-negative".to_owned());}
    let size=total.to_usize().filter(|&n|n<=isize::MAX as usize)
                  .ok_or_else(||"OverflowError: Python int too large to convert to C ssize_t".to_owned())?;
    Ok((prefix,size))
}

fn class_random_sample_bucket(prefix:&[Int],rank:usize)->usize{
    let rank=Int::exact_small(rank as i128);
    let (mut lo,mut hi)=(0,prefix.len());
    while lo<hi{
        let mid=lo+(hi-lo)/2;
        if rank<prefix[mid]{hi=mid;}else{lo=mid+1;}
    }
    lo
}
'''
