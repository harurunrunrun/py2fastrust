"""``open(0)``: a text file over standard input with universal newlines.

CPython's open(0) builds its own TextIOWrapper on file descriptor 0 with
``newline=None``, so "\\r\\n" and a lone "\\r" both read as "\\n" (sys.stdin on
POSIX uses ``newline="\\n"`` and translates nothing). The wrapper has its own
buffer; this adapter reads through the shared native input buffer, which is
exact only when no other standard-input reader exists. It is therefore
admitted for a single ``open(0)`` evaluated at most once (module level, outside
loops, functions and comprehensions) in a program without input() or sys.stdin.
Reads consume decoded chunks up to either newline character. A CR at the end
of a chunk reads enough input to distinguish a lone CR from CRLF.
"""
import ast

TAG = 'stdin_file'
METHODS = frozenset({'read', 'readline', 'readlines'})
_REPEATING = (ast.For, ast.AsyncFor, ast.While, ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef,
              ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


def _opens(tree):
    return [node for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'open']


def requires_frames(unit):
    return any(_descriptor_zero(node) for node in _opens(unit.tree))


def _descriptor_zero(node):
    return (len(node.args) == 1 and not node.keywords and isinstance(node.args[0], ast.Constant)
            and type(node.args[0].value) is int and node.args[0].value == 0)


def _reason(tree, call):
    if not _descriptor_zero(call):
        return 'open() of paths, other descriptors, or with mode/encoding arguments needs file-system and codec protocols; only open(0) is implemented'
    if len(_opens(tree)) != 1:
        return 'several open() calls would create separate buffered wrappers on standard input; a single open(0) is implemented'
    parents = {id(child): parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
    child, current = call, parents.get(id(call))
    while current is not None:
        # A loop iterable and a comprehension's first iterable run once, outside the repetition.
        once = (isinstance(current, (ast.For, ast.AsyncFor)) and child is current.iter
                or isinstance(current, ast.comprehension) and child is current.iter
                and isinstance(parents.get(id(current)), (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp))
                and parents[id(current)].generators[0] is current)
        if once and isinstance(current, ast.comprehension):
            child, current = parents[id(current)], parents.get(id(parents[id(current)]))
            continue
        if not once and (isinstance(current, _REPEATING) or isinstance(current, ast.With)):
            return 'this open(0) may be evaluated more than once or used as a context manager; a single module-level evaluation is implemented'
        child, current = current, parents.get(id(current))
    return None


def analyze_call(model, node, cell):
    from .native_classes import ClassUnsupported
    reason = _reason(model.tree, node)
    if reason is not None:
        raise ClassUnsupported(node, reason, proof='standard-input file wrapper ownership')
    if getattr(model, 'competing_standard_input_reader', False):
        _mixed_readers(node)
    model.open_stdin_site = node
    model.native_open_stdin_used = True
    return cell(TAG)


def _mixed_readers(node):
    from .native_classes import ClassUnsupported

    raise ClassUnsupported(node, 'mixing open(0) with input(), sys.stdin or os.read(0, ...) requires independent standard-input buffers',
                           proof='standard-input file wrapper ownership')


def competing_reader(model):
    """Record the resolved reader identity, regardless of source spelling or order."""
    opened = getattr(model, 'open_stdin_site', None)
    if opened is not None:
        _mixed_readers(opened)
    model.competing_standard_input_reader = True


def analyze_method(model, plan, node, receiver, arguments, keywords):
    from .native_classes import Cell, ClassUnsupported, shape
    if shape(receiver) != TAG:
        return None
    name = node.func.attr
    if name not in METHODS:
        raise ClassUnsupported(node, f'this standard-input file method {name!r} is not implemented; read(), readline(), readlines() and iteration are',
                               proof='standard-input file method protocol')
    if keywords or name == 'readlines' and arguments or len(arguments) > 1:
        raise ClassUnsupported(node, f'{name}() with a hint or keyword argument is not implemented for open(0); read(size) and readline(size) are',
                               proof='standard-input file size argument')
    for argument in arguments:
        from .native_types import alternatives
        if any(kind not in {'int', 'bool', 'none'} for kind in alternatives(shape(argument))):
            raise ClassUnsupported(node, f'{name}() size of this type needs its __index__ or TypeError path', types=(('size', shape(argument)),),
                                   proof='standard-input file size argument')
    if name == 'readlines':
        return model.cell(plan, node, 'list', (Cell('str'),))
    return model.cell(plan, node, 'str')


def emit_method(emitter, node, receiver, wanted, arguments=()):
    from .native_classes import Expression
    from .native_unions import project, union_kind
    if receiver.kind != TAG:
        return None
    name = node.func.attr
    if arguments:
        def size(kind, code):
            if kind == 'none':return 'None'
            number = emitter.number(Expression('(' + code + ').clone()', kind))
            wide = '(' + number + ').to_i128()' if emitter.model.integer == 'bigint' else 'Some((' + number + ') as i128)'
            return emitter.at(wide + '.filter(|value|isize::try_from(*value).is_ok()).map(|value|if value<0{None}else{Some(value as usize)}).ok_or_else(||"OverflowError: Python int too large to convert to C ssize_t".to_owned())', node)
        value = arguments[0]
        limit = project(value.kind, value.code, size) if union_kind(value.kind) else size(value.kind, value.code)
        call = emitter.at('class_file0_' + name + '_limited(&class_scope,' + limit + ')', node)
        return Expression(emitter.coerce(Expression('NativeText::from(' + call + ')', 'str'), wanted, node), wanted)
    call = emitter.at('class_file0_' + name + '(&class_scope)', node)
    if name == 'readlines':
        item = emitter.fresh()
        converted = emitter.coerce(Expression('NativeText::from(' + item + ')', 'str'), wanted.element, node)
        return Expression('class_list((' + call + ').into_iter().map(|' + item + '|' + converted + ').collect::<Vec<_>>())', wanted)
    return Expression(emitter.coerce(Expression('NativeText::from(' + call + ')', 'str'), wanted, node), wanted)


RUNTIME = r'''
impl StandardInput {
    fn read_universal_text(&mut self, limit: Option<usize>, line: bool) -> Result<String, StandardInputError> {
        let mut output = String::new();
        if limit.is_none() && !line {
            self.read_text_into(&mut output, None, false)?;
            return Ok(if output.contains('\r') { output.replace("\r\n", "\n").replace('\r', "\n") } else { output });
        }
        if limit == Some(0) {
            if line {
                if self.position == self.decoded.len() { self.fill_text()?; }
                if !self.eof && &self.decoded[self.position..] == "\r" {
                    self.fill_text()?;
                    self.decoded.insert(0, '\r');
                }
            }
            return Ok(output);
        }
        let mut remaining = limit.unwrap_or(usize::MAX);
        while remaining > 0 {
            if self.position == self.decoded.len() && !self.fill_text()? { break; }
            let available = &self.decoded[self.position..];
            let end = if limit.is_none() || available.len() <= remaining { available.len() }
                      else { available.char_indices().nth(remaining).map_or(available.len(), |(index, _)| index) };
            let bytes = &available.as_bytes()[..end];
            let boundary = bytes.iter().position(|&byte| matches!(byte, b'\r' | b'\n'));
            let stop = boundary.unwrap_or(end);
            let text = &available[..stop];
            output.push_str(text);
            remaining -= if text.is_ascii() { text.len() } else { text.chars().count() };
            self.position += stop;
            if boundary.is_some() {
                let carriage_return = bytes[stop] == b'\r';
                self.position += 1;
                if carriage_return {
                    if self.position == self.decoded.len() { self.fill_text()?; }
                    if self.decoded.as_bytes().get(self.position) == Some(&b'\n') { self.position += 1; }
                }
                output.push('\n');
                remaining -= 1;
                if line { break; }
            }
        }
        Ok(output)
    }
}
fn class_file0_readline(scope:&ClassScope)->Result<String,String>{
    class_file0_readline_limited(scope,None)
}
fn class_file0_read(scope:&ClassScope)->Result<String,String>{
    class_file0_read_limited(scope,None)
}
fn class_file0_readline_limited(scope:&ClassScope,limit:Option<usize>)->Result<String,String>{
    scope.io.borrow_mut().input.read_universal_text(limit,true).map_err(StandardInputError::native_message)
}
fn class_file0_read_limited(scope:&ClassScope,limit:Option<usize>)->Result<String,String>{
    scope.io.borrow_mut().input.read_universal_text(limit,false).map_err(StandardInputError::native_message)
}
fn class_file0_readlines(scope:&ClassScope)->Result<Vec<String>,String>{
    let mut lines=Vec::new();
    loop{let line=class_file0_readline(scope)?;if line.is_empty(){return Ok(lines);}lines.push(line);}
}
'''


def runtime(model):
    return RUNTIME if getattr(model, 'native_open_stdin_used', False) else ''
