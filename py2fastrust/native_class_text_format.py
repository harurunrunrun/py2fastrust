"""Original str.format templates and typed field operands."""
import ast
import _string
import string
from dataclasses import dataclass


@dataclass(frozen=True)
class Failure:
    message:str


@dataclass(frozen=True)
class Field:
    name:int|str
    conversion:str|None
    specification:tuple
    accesses:tuple=()


@dataclass(frozen=True)
class FormatSite:
    parts:tuple
    mapping:bool=False


class _AnyName:
    """format_map looks every named field up in its mapping at format time."""
    def __contains__(self,name):return True


def _named_only(parts):
    """format_map rejects positional fields when it reaches them (ValueError)."""
    result=[]
    for part in parts:
        if isinstance(part,Field):
            if isinstance(part.name,int):
                result.append(Failure('ValueError: Format string contains positional fields'));return tuple(result)
            nested=_named_only(part.specification)
            result.append(Field(part.name,part.conversion,nested,part.accesses))
            if any(isinstance(child,Failure)for child in nested):return tuple(result)
        else:result.append(part)
    return tuple(result)


def requires_frames(unit,analysis):
    return any(isinstance(node,ast.Call)and isinstance(node.func,ast.Attribute)
               and node.func.attr in ('format','format_map')for node in ast.walk(unit.tree))


def parse(template,count,keywords,*,numbering=None,depth=2,traversal=True):
    if depth<=0:return (Failure('ValueError: Max string recursion exceeded'),)
    numbering=[0]if numbering is None else numbering
    result=[]
    iterator=string.Formatter().parse(template)
    while True:
        try:literal,field,specification,conversion=next(iterator)
        except StopIteration:return tuple(result)
        except ValueError as error:
            return (*result,Failure('ValueError: '+str(error)))
        if literal:result.append(literal)
        if field is None:continue
        try:
            root,accesses=_string.formatter_field_name_split(field)
        except ValueError as error:
            return (*result,Failure('ValueError: '+str(error)))
        if root=='':
            if numbering[0]is None:
                return (*result,Failure('ValueError: cannot switch from manual field specification to automatic field numbering'))
            root=numbering[0];numbering[0]+=1
        elif isinstance(root,int):
            if numbering[0]not in (0,None):
                return (*result,Failure('ValueError: cannot switch from automatic field numbering to manual field specification'))
            numbering[0]=None
        if isinstance(root,int)and root>=count:
            return (*result,Failure(f'IndexError: Replacement index {root} out of range for positional args tuple'))
        if isinstance(root,str)and root not in keywords:
            return (*result,Failure('KeyError: '+repr(root)))
        path=[]
        while True:
            try:path.append(next(accesses))
            except StopIteration:break
            except ValueError as error:
                path.append(Failure('ValueError: '+str(error)))
                break
        if path and not traversal:
            if isinstance(path[0],Failure):return (*result,path[0])
            raise UnsupportedField(field)
        nested=(specification,)
        if conversion_error(conversion) is None and ('{'in specification or'}'in specification):
            nested=parse(specification,count,keywords,numbering=numbering,depth=depth-1,traversal=traversal)
        result.append(Field(root,conversion,nested,tuple(path)))
        # Parsing stops at an unconditional error in an expanded spec, just as
        # the format call itself does before visiting any following fields.
        if any(isinstance(part,Failure)for part in nested):return tuple(result)


class UnsupportedField(ValueError):
    pass


def tuple_members(kind, accesses):
    """Return (position, kind) projections for the original field path."""
    from .native_types import TupleType
    members=[]
    for access in accesses:
        if isinstance(access,Failure):return access.message
        is_attribute,key=access
        if is_attribute or not isinstance(kind,TupleType):
            raise UnsupportedField()
        if not isinstance(key,int):
            return 'TypeError: tuple indices must be integers or slices, not str'
        if key>=len(kind.fields):
            return 'IndexError: tuple index out of range'
        kind=kind.fields[key]
        members.append((key,kind))
    return members


def conversion_error(conversion):
    if conversion in {None,'s','r','a'}:return None
    value=conversion if 33<=ord(conversion)<127 else '\\x'+format(ord(conversion),'x')
    return 'ValueError: Unknown conversion specifier '+value


def _analyze_fields(model,plan,node,parts,lookup,environment,path=()):
    from .native_classes import ClassUnsupported,shape
    from .native_formatting import analyze_format
    from .native_source_display import analyze as analyze_display
    for index,part in enumerate(parts):
        if isinstance(part,Failure):break
        if not isinstance(part,Field):continue
        value=lookup(part.name)
        if part.accesses:
            kind=shape(value)
            if kind is None and not model.final:continue
            try:members=tuple_members(kind,part.accesses)
            except UnsupportedField:
                raise ClassUnsupported(node,'str.format field needs typed attribute or subscript traversal; constant positions of fixed tuples are implemented',
                                       types=(('field root',kind),),proof='string format field traversal') from None
            if isinstance(members,str):break
            value=model.cell_for_kind(members[-1][1])
        if conversion_error(part.conversion) is not None:break
        if part.conversion is not None:
            analyze_display(model,plan,node,value,environment,part.conversion in {'r','a'})
        identity=(*path,index)
        _analyze_fields(model,plan,node,part.specification,lookup,environment,identity)
        if part.conversion is None:
            nonempty=all(isinstance(child,str)for child in part.specification)and bool(''.join(part.specification))
            analyze_format(model,plan,node,value,environment,nonempty=nonempty,identity=identity)


def _analyze_map(model,plan,node,arguments,environment):
    from .native_classes import ClassUnsupported,shape
    from .native_class_mappings import mapping_kind
    if not isinstance(node.func.value,ast.Constant)or not isinstance(node.func.value.value,str):
        raise ClassUnsupported(node,'str.format_map with a nonliteral template needs runtime field parsing; literal templates are implemented',proof='literal string format template')
    if node.keywords or len(node.args)!=1 or len(arguments)!=1 or isinstance(node.args[0],ast.Starred):
        raise ClassUnsupported(node,'str.format_map takes exactly one mapping argument; other call shapes need the TypeError path',proof='string format_map argument binding')
    kind=shape(arguments[0])
    if kind is None:return model.cell(plan,node)if not model.final else None
    if not(mapping_kind(kind)and kind.record.category=='dict'and kind.record.flavor in {'dict','Counter'}and shape(kind.record.key)=='str'):
        raise ClassUnsupported(node,'str.format_map is implemented for dictionaries with str keys; other mappings need their __getitem__ protocol',types=(('mapping',kind),),proof='string format_map mapping protocol')
    try:parts=_named_only(parse(node.func.value.value,1<<30,_AnyName(),traversal=False))
    except UnsupportedField as error:
        raise ClassUnsupported(node,'str.format_map field '+repr(str(error))+' needs typed attribute or subscript traversal',proof='string format field traversal')from None
    if not hasattr(model,'text_format_sites'):model.text_format_sites={}
    model.text_format_sites[(plan.index,id(node))]=FormatSite(parts,True)
    if environment is not None:
        _analyze_fields(model,plan,node,parts,lambda name:kind.record.value,environment)
    return model.cell(plan,node,'str')


def analyze(model,plan,node,receiver,arguments,keywords,environment=None):
    from .native_classes import ClassUnsupported,shape
    if node.func.attr=='format_map'and shape(receiver)=='str':return _analyze_map(model,plan,node,arguments,environment)
    if node.func.attr!='format'or shape(receiver)!='str':return None
    if (any(isinstance(argument,ast.Starred)for argument in node.args)
            or any(keyword.arg is None for keyword in node.keywords)
            or len(arguments)!=len(node.args)or len(keywords)!=len(node.keywords)):
        raise ClassUnsupported(node,'expanded str.format arguments need ordered captured field binding; only original explicit positional and keyword arguments are implemented',proof='string format argument binding')
    if not isinstance(node.func.value,ast.Constant)or not isinstance(node.func.value.value,str):
        from .native_dynamic_text_format import analyze
        return analyze(model,plan,node,arguments,keywords)
    parts=parse(node.func.value.value,len(arguments),{name for name,_ in keywords})
    if not hasattr(model,'text_format_sites'):model.text_format_sites={}
    model.text_format_sites[(plan.index,id(node))]=FormatSite(parts)
    if environment is not None:
        named=dict(keywords)
        _analyze_fields(model,plan,node,parts,lambda name:arguments[name]if isinstance(name,int)else named[name],environment)
    # Every argument is analyzed by the ordinary call path. Their field types
    # can settle through constructor/loop inference before final emission.
    return model.cell(plan,node,'str')


def emit(emitter,node,receiver,arguments,keywords,wanted):
    from .native_classes import Expression
    from .native import _string
    from .native_class_builtins import _error
    from .native_formatting import conversion,format_value
    site=getattr(emitter.model,'text_format_sites',{}).get((emitter.plan.index,id(node)))
    if site is None:return None
    if site == 'dynamic':
        from .native_dynamic_text_format import emit
        return emit(emitter,node,receiver,arguments,keywords,wanted)
    if site.mapping:
        # Each named field is looked up in the mapping when it is formatted (KeyError or __missing__).
        from .native_classes import shape
        owner=arguments[0];value_kind=shape(owner.kind.record.value)
        class Lookups(dict):
            def __missing__(self,name):
                key=Expression('NativeText::from('+_string(name)+'.to_owned())','str')
                return emitter.model.mappings.emit_get(emitter,node,Expression('('+owner.code+').clone()',owner.kind),key,value_kind)
        keywords=Lookups()
    def build(parts,path=()):
        result=emitter.fresh();code=[f'let mut {result}=String::new();']
        for index,part in enumerate(parts):
            if isinstance(part,str):
                if part:code.append(f'{result}.push_str({_string(part)});')
            elif isinstance(part,Failure):
                failure=_error(emitter,node,'str',_string(part.message)+'.to_owned()')
                code.append(f'let _={failure.code};')
                break
            else:
                value=arguments[part.name]if isinstance(part.name,int)else keywords[part.name]
                if site.mapping:
                    before,value=emitter.capture(value)
                    code.append(before)
                if part.accesses:
                    members=tuple_members(value.kind,part.accesses)
                    if isinstance(members,str):
                        failure=_error(emitter,node,'str',_string(members)+'.to_owned()')
                        code.append(f'let _={failure.code};')
                        break
                    for position,kind in members:
                        value=Expression(f'({value.code}).{position}.clone()',kind)
                invalid=conversion_error(part.conversion)
                if invalid is not None:
                    failure=_error(emitter,node,'str',_string(invalid)+'.to_owned()')
                    code.append(f'let _={failure.code};')
                    break
                if part.conversion is not None:
                    before,value=emitter.capture(conversion(emitter,node,value,ord(part.conversion)))
                    code.append(before)
                if part.specification==('',)and value.kind in {'int','bool','int_bool','str'}:
                    rendered=conversion(emitter,node,value,115)
                    code.append(f'{result}.push_str(&({rendered.code}));')
                    continue
                identity=(*path,index)
                before,specification=emitter.capture(build(part.specification,identity));code.append(before)
                formatted=format_value(emitter,node,value,specification,identity=identity)
                code.append(f'{result}.push_str(&({formatted.code}));')
        constant=''.join(parts)if all(isinstance(part,str)for part in parts)else None
        return Expression('{'+''.join(code)+f'NativeText::from({result})'+'}','str',constant)
    return build(site.parts)
