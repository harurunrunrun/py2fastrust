"""str.expandtabs(tabsize=8) following unicode_expandtabs_impl (Objects/unicodeobject.c).

Tabs advance to the next multiple of ``tabsize`` columns (a non-positive size
drops them); newline and carriage return reset the column; every other code
point advances it by one. A tabsize beyond the C int range raises CPython's
OverflowError.
"""
import ast


def _sites(model):
    if not hasattr(model, 'expandtabs_sites'):model.expandtabs_sites = {}
    return model.expandtabs_sites


def analyze_call(model, plan, node, environment):
    from .native_classes import ClassUnsupported, shape, domain
    function = node.func
    if not (isinstance(function, ast.Attribute) and function.attr == 'expandtabs'):return None
    receiver = model.expression(plan, function.value, environment)
    tag = domain(shape(receiver))
    if tag is None and not model.final:return model.cell(plan, node)
    if tag != 'str':return None
    arguments = list(node.args) + [keyword.value for keyword in node.keywords]
    if (len(arguments) > 1 or any(isinstance(argument, ast.Starred) for argument in node.args)
            or any(keyword.arg != 'tabsize' for keyword in node.keywords)):
        raise ClassUnsupported(node, 'str.expandtabs takes one optional tabsize argument; this binding needs the TypeError path', proof='str.expandtabs signature')
    for argument in arguments:
        kind = shape(model.expression(plan, argument, environment))
        if kind is None and not model.final:return model.cell(plan, node)
        if kind not in {'int', 'bool'}:
            raise ClassUnsupported(argument, 'str.expandtabs tabsize must be a builtin int here; other values need __index__ or the TypeError path', types=(('tabsize', kind),), proof='str.expandtabs tabsize conversion')
    _sites(model)[(plan.index, id(node))] = True
    model.expandtabs_required = True
    return model.cell(plan, node, 'str')


def emit_call(emitter, node):
    from .native_classes import Expression
    if (emitter.plan.index, id(node)) not in _sites(emitter.model):return None
    before, receiver = emitter.capture(emitter.expression(node.func.value))
    arguments = list(node.args) + [keyword.value for keyword in node.keywords]
    size = 'Some(8_i128)'
    if arguments:
        more, value = emitter.capture(emitter.expression(arguments[0]))
        before += more
        number = emitter.number(value)
        size = number + '.to_i128()' if emitter.model.integer == 'bigint' else 'Some((' + number + ') as i128)'
    text = emitter.fresh()
    call = emitter.at('class_text_expandtabs((' + receiver.code + ').as_str(),' + size + ')', node)
    return Expression('{' + before + 'let ' + text + '=' + call + ';NativeText::from(' + text + ')}', 'str')


RUNTIME = r'''
fn class_text_expandtabs(text:&str,size:Option<i128>)->Result<String,String>{
 let size=size.filter(|value|*value>=i32::MIN as i128&&*value<=i32::MAX as i128).ok_or_else(||"OverflowError: Python int too large to convert to C int".to_owned())?;
 let mut out=String::with_capacity(text.len());let mut column:i128=0;
 for character in text.chars(){
  if character=='\t'{if size>0{let spaces=size-column%size;column+=spaces;for _ in 0..spaces{out.push(' ');}}}
  else{out.push(character);column+=1;if character=='\n'||character=='\r'{column=0;}}
 }
 Ok(out)
}
'''


def runtime(model):
    return RUNTIME if getattr(model, 'expandtabs_required', False) else ''
