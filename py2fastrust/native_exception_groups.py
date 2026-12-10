"""Native ExceptionGroup construction, subgroup dispatch and traceback output."""


def is_group(owner):
    return owner.name == 'ExceptionGroup' and owner.ordinal is None


def constructor_error(model, node, positional, keywords):
    from .native_classes import ClassUnsupported, shape
    from .native_types import ListType, TupleSequenceType, TupleType, alternatives

    if keywords:
        return 'ExceptionGroup() takes no keyword arguments'
    if len(positional) != 2:
        return f'BaseExceptionGroup.__new__() takes exactly 2 arguments ({len(positional)} given)'
    label, children = map(shape, positional)
    if label not in {None, 'str'}:
        raise ClassUnsupported(node, 'ExceptionGroup needs a native string message', types=(('message', label),))
    for child in alternatives(children):
        if child is None and not model.final:
            continue
        if not isinstance(child, (ListType, TupleSequenceType, TupleType)):
            raise ClassUnsupported(node, 'ExceptionGroup needs a list or tuple of exception instances',
                                   types=(('exceptions', child),), proof='typed exception-group children')
    return None


def emit_constructor(emitter, node, record, positional, wanted):
    from .native_classes import Expression
    from .native_types import EmptyType, ListType, TupleType
    from .native_unions import project

    from .native_exception_values import ExceptionValue

    def error(item_kind, item_code, index):
        if isinstance(item_kind, EmptyType):
            return 'native_empty::<Result<NativeError,String>>(' + item_code + ')'
        if not isinstance(item_kind, ExceptionValue):
            return '{let _=&(' + item_code + ');Err(format!("ValueError: Item {} of second argument (exceptions) is not an exception",' + index + '))}'
        group = f'Some(({item_code}).group.clone())' if is_group(item_kind.record.owner) else 'None'
        return (f'Ok(class_group_item(({item_code}).payload.clone(),({item_code}).trace.clone(),'
                f'{group},{node.lineno},{emitter.location_code()}))')

    def collect(kind, code):
        if isinstance(kind, TupleType):
            items = [project(part, f'({code}).{index}',
                             lambda part, text: error(part, text, str(index))) for index, part in enumerate(kind.fields)]
            return '[' + ','.join(items) + '].into_iter().collect::<Result<Vec<NativeError>,String>>()'
        index, item = emitter.fresh(), emitter.fresh()
        body = project(kind.element, '(*' + item + ')', lambda part, text: error(part, text, index))
        source = '(' + code + ')' + ('.borrow()' if isinstance(kind, ListType) else '')
        return source + '.iter().enumerate().map(|(' + index + ',' + item + ')|' + body + ').collect::<Result<Vec<NativeError>,String>>()'

    child = positional[1]
    values = emitter.at(project(child.kind, child.code, collect), node)
    group = emitter.fresh()
    checked = emitter.at('ClassExceptionGroup::new(' + emitter.show(positional[0], node) + ',' + values + ')', node)
    code = ('{let ' + group + '=' + checked + ';'
            f'Rc::new(ClassExceptionValue{record.index}{{payload:Rc::new(ClassExceptionPayload{record.index}'
            f'{{text:{group}.text()}}),trace:class_exception_state_new(&class_scope),group:{group}}})' + '}')
    return emitter.encoded(code, ExceptionValue(record), wanted, node)


def payload(record, typed_args):
    index = record.index
    return (
        f'struct ClassExceptionPayload{index}{{text:String}}',
        f'impl std::fmt::Debug for ClassExceptionPayload{index}{{fn fmt(&self,f:&mut std::fmt::Formatter<\'_>)->std::fmt::Result{{f.write_str("ExceptionGroup")}}}}',
        f'impl ClassExceptionPayload for ClassExceptionPayload{index}{{fn class_kind(&self)->ClassExceptionKind{{ClassExceptionKind::ExceptionGroup}}'
        'fn class_name(&self)->&\'static str{"ExceptionGroup"}fn class_str(&self)->String{self.text.clone()}' + typed_args + '}',
        f'struct ClassExceptionValue{index}{{payload:Rc<ClassExceptionPayload{index}>,trace:Rc<RefCell<Option<NativeError>>>,group:ClassExceptionGroup}}',
    )


def emit_dispatch(emitter, node, error, handlers, result_type):
    from .native_exception_handlers import _match, _protected

    remaining, raised, reraised, current, matched, rest = (emitter.fresh() for _ in range(6))
    lines = [f'let mut {remaining}=Some({error}.clone());let mut {raised}=Vec::new();let mut {reraised}=Vec::new();']
    for handler in handlers:
        branch = _match('leaf', handler.names)
        region = _protected(emitter, handler.node.body, result_type,
                            bind=None if handler.node.name is None else (handler, matched), active=matched)
        candidate = emitter.fresh()
        lines.append(
            f'if let Some({current})={remaining}.take(){{'
            f'let ({matched},{rest})=class_group_split(&{current},|leaf|{branch},{node.lineno},{emitter.location_code()});'
            f'{remaining}={rest};if let Some({matched})={matched}{{if let Err(mut {candidate})={region}{{'
            f'if class_group_reraise(&{candidate},&{matched}){{{reraised}.push({candidate});}}else{{'
            f'class_exception_attach_context(&mut {candidate},{matched});{raised}.push({candidate});}}}}}}}}'
        )
    tail = f'class_group_merge({error},{remaining},{reraised},{raised},{node.lineno},{emitter.location_code()})'
    return '{' + ''.join(lines) + 'match ' + tail + '{Some(error)=>Err(error),None=>Ok(ClassWithFlow::Normal)}}'


RUNTIME = r'''
#[derive(Clone,Debug)]
struct ClassExceptionGroup { label:String, children:Vec<NativeError> }
impl ClassExceptionGroup {
 fn new(label:String,children:Vec<NativeError>)->Result<Self,String> {
  if children.is_empty(){return Err("ValueError: second argument (exceptions) must be a non-empty sequence".into());}
  if children.iter().any(|child|matches!(child.exception_kind,Some(ClassExceptionKind::BaseException))){
   return Err("TypeError: Cannot nest BaseExceptions in an ExceptionGroup".into());
  }
  Ok(Self{label,children})
 }
 fn text(&self)->String {
  let count=self.children.len();
  format!("{} ({} sub-exception{})",self.label,count,if count==1{""}else{"s"})
 }
}
fn class_group_item(payload:Rc<dyn ClassExceptionPayload>,origin:Rc<RefCell<Option<NativeError>>>,
                    group:Option<ClassExceptionGroup>,line:usize,function:__LOCATION__)->NativeError {
 let snapshot=origin.borrow().clone();
 let mut error=snapshot.unwrap_or_else(||{
  let mut error=native_error(payload.class_message(),line,function);
  error.origin_visible=false;error.exception_kind=Some(payload.class_kind());
  error.payload=Some(payload);error.group=group;error
 });
 error.origin=Some(origin);error
}
fn class_group_derive(mut error:NativeError,group:ClassExceptionGroup)->NativeError {
 error.origin=None;error.payload=None;error.message=format!("ExceptionGroup: {}",group.text());
 error.exception_kind=Some(ClassExceptionKind::ExceptionGroup);error.group=Some(group);error
}
fn class_group_new(children:Vec<NativeError>,line:usize,function:__LOCATION__)->NativeError {
 let mut error=native_error(String::new(),line,function);error.origin_visible=false;
 class_group_derive(error,ClassExceptionGroup{label:String::new(),children})
}
fn class_group_reraise(left:&NativeError,right:&NativeError)->bool {
 fn same_context(left:Option<&NativeError>,right:Option<&NativeError>)->bool {
  match (left,right){(None,None)=>true,(Some(a),Some(b))=>class_exception_same_error(a,b),_=>false}
 }
 left.group.is_some()&&right.group.is_some()
  &&left.line==right.line&&left.function==right.function&&left.frames==right.frames
  &&same_context(left.cause.as_deref(),right.cause.as_deref())
  &&same_context(left.context.as_deref(),right.context.as_deref())__GROUP_NOTES_MATCH__
}
fn class_group_partition(error:&NativeError,matches:&impl Fn(&NativeError)->bool)->(Option<NativeError>,Option<NativeError>) {
 let mut current=class_exception_current(error);
 if matches(&current){return (Some(current),None);}
 let Some(group)=current.group.take() else {return (None,Some(current));};
 let mut yes=Vec::new();let mut no=Vec::new();
 for child in &group.children {
  let (matched,rest)=class_group_partition(child,matches);
  yes.extend(matched);no.extend(rest);
 }
 let derive=|children:Vec<NativeError>|if children.is_empty(){None}else{
  let mut derived=class_group_derive(current.clone(),ClassExceptionGroup{label:group.label.clone(),children});
  derived.suppress_context=true;Some(derived)
 };
 (derive(yes),derive(no))
}
fn class_group_split(error:&NativeError,match_leaf:impl Fn(&NativeError)->bool,
                     line:usize,function:__LOCATION__)->(Option<NativeError>,Option<NativeError>) {
 let (matched,rest)=class_group_partition(error,&match_leaf);
 if error.group.is_some(){(matched,rest)}else{(matched.map(|value|class_group_new(vec![value],line,function)),rest)}
}
fn class_group_leaf_ids(error:&NativeError,ids:&mut std::collections::HashSet<usize>,detached:&mut Vec<NativeError>) {
 if let Some(group)=&error.group {
  for child in &group.children{class_group_leaf_ids(child,ids,detached);}
 }else if let Some(origin)=&error.origin {
  ids.insert(Rc::as_ptr(origin)as usize);
 }else{detached.push(error.clone());}
}
fn class_group_merge(original:NativeError,residual:Option<NativeError>,
                     mut reraised:Vec<NativeError>,mut raised:Vec<NativeError>,
                     line:usize,function:__LOCATION__)->Option<NativeError> {
 reraised.extend(residual);
 if original.group.is_some()&&!reraised.is_empty() {
  let mut ids=std::collections::HashSet::new();let mut detached=Vec::new();
  for part in &reraised{class_group_leaf_ids(part,&mut ids,&mut detached);}
  let (rest,_)=class_group_partition(&original,&|leaf|leaf.group.is_none()&&match &leaf.origin{
    Some(origin)=>ids.contains(&(Rc::as_ptr(origin)as usize)),
    None=>detached.iter().any(|part|class_exception_same_error(part,leaf)),
  });
  raised.extend(rest);
 }else{raised.extend(reraised);}
 match raised.len() {0=>None,1=>raised.pop(),_=>Some(class_group_new(raised,line,function))}
}
'''


def runtime(location, frames, *, notes=False):
    code = (RUNTIME + RENDER).replace('__LOCATION__', location).replace('__GROUP_FRAMES__', frames)
    code = code.replace('__GROUP_NOTES_MATCH__', '&&left.notes==right.notes' if notes else '')
    return code.replace('__GROUP_NOTES__', 'for note in &error.notes{self.emit(note,"|");}' if notes else '')


RENDER = r'''
struct ClassGroupPrint { depth:usize, need_close:bool, seen:std::collections::HashSet<usize> }
impl ClassGroupPrint {
 fn emit(&self,text:&str,margin:&str) {
  if self.depth==0{eprintln!("{}",text);return;}
  let indent=" ".repeat(self.depth*2);
  for line in text.split('\n'){eprintln!("{}{} {}",indent,margin,line);}
 }
 fn frames(&self,error:&NativeError) {
  __GROUP_FRAMES__
 }
 fn render(&mut self,error:&NativeError)->bool {
  let current=class_exception_current(error);let error=&current;
  let origin=error.origin.as_ref().map(|id|Rc::as_ptr(id)as usize);
  if origin.is_some_and(|id|!self.seen.insert(id)){return false;}
  if let Some(cause)=&error.cause {
   if self.render(cause){self.emit("\nThe above exception was the direct cause of the following exception:\n","|");}
  }else if let Some(context)=error.context.as_ref().filter(|_|!error.suppress_context){
   if self.render(context){self.emit("\nDuring handling of the above exception, another exception occurred:\n","|");}
  }
  let has_frames=error.origin_visible||!error.frames.is_empty();
  if let Some(group)=&error.group{
   if self.depth>10{self.emit("... (max_group_depth is 10)","|");}
   else{
    let top=self.depth==0;
    if top{self.depth=1;}
    if has_frames{
     self.emit("Exception Group Traceback (most recent call last):",if top{"+"}else{"|"});
     self.frames(error);
    }
    self.emit(&class_exception_message(error),"|");
    __GROUP_NOTES__
    self.need_close=false;
    let count=group.children.len();
    for index in 0..count.min(16){
     let last=index+1==count.min(16);
     if last{self.need_close=true;}
     let title=if index>=15{"...".to_owned()}else{(index+1).to_string()};
     eprintln!("{}{}+---------------- {} ----------------"," ".repeat(self.depth*2),if index==0{"+-"}else{"  "},title);
     self.depth+=1;
     if index>=15 {
      let more=count-15;
      self.emit(&format!("and {} more exception{}",more,if more==1{""}else{"s"}),"|");
     }else{self.render(&group.children[index]);}
     if last&&self.need_close{
      eprintln!("{}+------------------------------------"," ".repeat(self.depth*2));
      self.need_close=false;
     }
     self.depth-=1;
    }
    if top{self.depth=0;}
   }
  }else{
   if has_frames{self.emit("Traceback (most recent call last):","|");self.frames(error);}
   self.emit(&class_exception_message(error),"|");
   __GROUP_NOTES__
  }
  if let Some(id)=origin{self.seen.remove(&id);}
  true
 }
}
fn class_group_render_error(error:&NativeError){
 ClassGroupPrint{depth:0,need_close:false,seen:std::collections::HashSet::new()}.render(error);
}
'''
