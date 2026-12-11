// Typed compiled-future calls. A waiting call polls its result channel; the
// iterative executor polls each callee on a separate heap-stack entry.
use std::cell::RefCell;
use std::future::Future;
use std::pin::Pin;
use std::rc::Rc;
use std::sync::Arc;
use std::task::{Context, Poll, Wake, Waker};

type ClassResult<T> = Result<T, NativeError>;
type ClassFuture<T> = Pin<Box<dyn Future<Output = ClassResult<T>>>>;
type ClassTask = Pin<Box<dyn Future<Output = ()>>>;
type ClassList<T> = Rc<RefCell<Vec<T>>>;

struct ClassControl { child: Option<ClassTask>, depth: usize, limit: usize }
struct ClassIo { input: StandardInput, output: String, error: String }
// sys.stderr is line buffered (CPython 3.9+): text is written out when a
// write contains a newline, and at exit.
fn class_stderr_write(scope:&ClassScope,text:&str){
    let mut io=scope.io.borrow_mut();io.error.push_str(text);
    if text.contains('\n'){use std::io::Write as _;let _=std::io::stderr().write_all(io.error.as_bytes());io.error.clear();}
}
fn class_stderr_flush(scope:&ClassScope){
    let mut io=scope.io.borrow_mut();
    if !io.error.is_empty(){use std::io::Write as _;let _=std::io::stderr().write_all(io.error.as_bytes());io.error.clear();}
}
#[derive(Clone)]
struct ClassScope { control: Rc<RefCell<ClassControl>>, io: Rc<RefCell<ClassIo>> }
impl ClassScope {
    fn new() -> Self {
        Self {control:Rc::new(RefCell::new(ClassControl{child:None,depth:0,limit:1000})),
              io:Rc::new(RefCell::new(ClassIo{input:StandardInput::new(),output:String::new(),error:String::new()}))}
    }
}
struct ClassSyncDepth<'a>(&'a ClassScope);
impl Drop for ClassSyncDepth<'_> {
    fn drop(&mut self) { self.0.control.borrow_mut().depth-=1; }
}
fn class_sync_call<T>(scope:&ClassScope,call:impl FnOnce()->ClassResult<T>,line:usize,caller:&'static str)->ClassResult<T> {
    {
        let mut control=scope.control.borrow_mut();
        if control.depth>=control.limit {
            return Err(native_error("RecursionError: maximum recursion depth exceeded".into(),line,caller));
        }
        control.depth+=1;
    }
    let _depth=ClassSyncDepth(scope);
    call().map_err(|mut error|{error.frames.push((line,caller));error})
}
struct ClassNoop;
impl Wake for ClassNoop { fn wake(self: Arc<Self>) {} }
struct ClassCall<T> {
    scope: ClassScope, future: Option<ClassFuture<T>>,
    result: Rc<RefCell<Option<ClassResult<T>>>>,
    line: usize, caller: &'static str,
}
fn class_call<T: 'static>(scope: ClassScope, future: ClassFuture<T>, line:usize, caller:&'static str) -> ClassCall<T> {
    ClassCall {scope,future:Some(future),result:Rc::new(RefCell::new(None)),line,caller}
}
impl<T: 'static> Future for ClassCall<T> {
    type Output = ClassResult<T>;
    fn poll(self: Pin<&mut Self>, _context: &mut Context<'_>) -> Poll<Self::Output> {
        let this=self.get_mut();
        if let Some(result)=this.result.borrow_mut().take() {
            return Poll::Ready(result.map_err(|mut error|{error.frames.push((this.line,this.caller));error}));
        }
        if let Some(future)=this.future.take() {
            let mut control=this.scope.control.borrow_mut();
            if control.depth>=control.limit {
                return Poll::Ready(Err(native_error("RecursionError: maximum recursion depth exceeded".into(),this.line,this.caller)));
            }
            let result=this.result.clone();
            control.child=Some(Box::pin(async move {let value=future.await;*result.borrow_mut()=Some(value);}));
        }
        Poll::Pending
    }
}
fn class_execute<T: 'static>(scope:ClassScope, future:ClassFuture<T>) -> ClassResult<T> {
    let result=Rc::new(RefCell::new(None));
    let completed=result.clone();
    let root:ClassTask=Box::pin(async move {let value=future.await;*completed.borrow_mut()=Some(value);});
    let mut stack=vec![root];
    let waker=Waker::from(Arc::new(ClassNoop));
    let mut context=Context::from_waker(&waker);
    while let Some(mut task)=stack.pop() {
        scope.control.borrow_mut().depth=stack.len()+1;
        match task.as_mut().poll(&mut context) {
            Poll::Ready(())=>{},
            Poll::Pending=>{
                stack.push(task);
                let child=scope.control.borrow_mut().child.take().expect("compiled call must schedule its callee");
                stack.push(child);
            }
        }
    }
    let value=result.borrow_mut().take().expect("compiled entry must finish");
    value
}

// Hybrid recursion: a recursive source call runs as a direct Rust call while
// this thread's native stack stays within a fixed budget; deeper calls run
// their compiled future on a nested executor whose frames live on the heap.
thread_local!{static CLASS_HYBRID_BASE:std::cell::Cell<usize>=const{std::cell::Cell::new(0)};}
#[inline(always)]
fn class_hybrid_direct()->bool{
    let marker=0u8;let here=&marker as *const u8 as usize;
    CLASS_HYBRID_BASE.with(|base|{
        if base.get()==0{base.set(here);}
        base.get().saturating_sub(here)<(4<<20)
    })
}
fn class_execute_nested<T: 'static>(scope:&ClassScope, future:ClassFuture<T>) -> ClassResult<T> {
    let base=scope.control.borrow().depth;
    let result=Rc::new(RefCell::new(None));
    let completed=result.clone();
    let root:ClassTask=Box::pin(async move {let value=future.await;*completed.borrow_mut()=Some(value);});
    let mut stack=vec![root];
    let waker=Waker::from(Arc::new(ClassNoop));
    let mut context=Context::from_waker(&waker);
    while let Some(mut task)=stack.pop() {
        scope.control.borrow_mut().depth=base+stack.len();
        match task.as_mut().poll(&mut context) {
            Poll::Ready(())=>{},
            Poll::Pending=>{
                stack.push(task);
                let child=scope.control.borrow_mut().child.take().expect("compiled call must schedule its callee");
                stack.push(child);
            }
        }
    }
    scope.control.borrow_mut().depth=base;
    let value=result.borrow_mut().take().expect("compiled entry must finish");
    value
}

fn class_list<T>(values:Vec<T>) -> ClassList<T> {Rc::new(RefCell::new(values))}
#[inline]
fn class_slice_get<'a,T>(values:&'a[T],index:&NativeInt)->Result<&'a T,String> {
    class_index_size(index)?;
    class_normalize_index(index,values.len()).and_then(|offset|values.get(offset))
        .ok_or_else(||"IndexError: list index out of range".into())
}
#[inline]
fn class_slice_get_mut<'a,T>(values:&'a mut[T],index:&NativeInt)->Result<&'a mut T,String> {
    class_index_size(index)?;
    class_normalize_index(index,values.len()).and_then(|offset|values.get_mut(offset))
        .ok_or_else(||"IndexError: list assignment index out of range".into())
}
#[inline(always)]
fn class_list_get<T:Clone>(values:&ClassList<T>,index:&NativeInt)->Result<T,String> {
    // Only the element clone runs while this read is live; it runs no source
    // code, so no mutable borrow can start. Skip the shared-borrow count write.
    let values=unsafe{values.try_borrow_unguarded()}.expect("already mutably borrowed");
    if let Some(value)=class_fast_offset(index).and_then(|offset|values.get(offset)){return Ok(value.clone());}
    class_slice_get(&values,index).cloned()
}
#[inline(always)]
fn class_list_set<T>(values:&ClassList<T>,index:&NativeInt,value:T)->Result<(),String> {
    let mut values=values.borrow_mut();
    if let Some(slot)=class_fast_offset(index).and_then(|offset|values.get_mut(offset)){*slot=value;return Ok(());}
    *class_slice_get_mut(&mut values,index)?=value;Ok(())
}
fn class_list_pop<T>(values:&ClassList<T>,index:&NativeInt)->Result<T,String> {
    let mut values=values.borrow_mut();
    if values.is_empty(){return Err("IndexError: pop from empty list".into());}
    let index=class_index(index,values.len()).map_err(|_|"IndexError: pop index out of range".to_string())?;
    Ok(values.remove(index))
}
fn class_list_repeat<T:Clone>(values:&ClassList<T>,count:&NativeInt)->Result<ClassList<T>,String> {
    let count=class_repetition_count(count)?;let values=values.borrow();
    if count==0||values.is_empty(){return Ok(class_list(Vec::new()));}
    let length=values.len().checked_mul(count).ok_or_else(||"MemoryError: list is too large".to_string())?;
    let mut result=Vec::new();result.try_reserve(length).map_err(|_|"MemoryError: cannot allocate list".to_string())?;
    if values.len()==1 {result.resize(length,values[0].clone());}
    else {for _ in 0..count {result.extend(values.iter().cloned());}}
    Ok(class_list(result))
}
fn class_list_repeat_in_place<T:Clone>(values:&ClassList<T>,count:&NativeInt)->Result<(),String> {
    let count=class_repetition_count(count)?;let mut values=values.borrow_mut();
    if count==0 {values.clear();return Ok(());}
    if count==1||values.is_empty(){return Ok(());}
    let original=values.len();
    let length=original.checked_mul(count).ok_or_else(||"MemoryError: list is too large".to_string())?;
    values.try_reserve(length-original).map_err(|_|"MemoryError: cannot allocate list".to_string())?;
    for _ in 1..count {for index in 0..original {let item=values[index].clone();values.push(item);}}
    Ok(())
}
fn class_list_extend<T:Clone>(values:&ClassList<T>,other:&ClassList<T>) {
    let incoming=other.borrow().clone();values.borrow_mut().extend(incoming);
}
fn class_list_concat<T:Clone>(values:&ClassList<T>,other:&ClassList<T>)->ClassList<T> {
    let mut result=values.borrow().clone();result.extend(other.borrow().iter().cloned());class_list(result)
}
fn class_unpack_length(length:usize,count:usize)->Result<(),String> {
    if length<count{return Err(format!("ValueError: not enough values to unpack (expected {count}, got {length})"));}
    if length>count{return Err(format!("ValueError: too many values to unpack (expected {count}, got {length})"));}
    Ok(())
}
fn class_unpack<T:Clone>(values:&ClassList<T>,count:usize)->Result<Vec<T>,String> {
    let values=values.borrow();
    class_unpack_length(values.len(),count)?;
    Ok(values.clone())
}

#[derive(Clone)]
struct ClassRange {start:NativeInt,stop:NativeInt,step:NativeInt}
#[inline]
fn class_range(start:NativeInt,stop:NativeInt,step:NativeInt)->Result<ClassRange,String> {
    NativeRange::new(start.clone(),stop.clone(),step.clone())?;
    Ok(ClassRange{start,stop,step})
}
impl ClassRange {
    #[inline]
    fn iter(&self)->NativeRange {NativeRange::new(self.start.clone(),self.stop.clone(),self.step.clone()).unwrap()}
}

fn class_read(scope:&ClassScope,binary:bool,line:bool,builtin_input:bool)->Result<ClassRead,String> {
    let mut io=scope.io.borrow_mut();
    if builtin_input&&!io.output.is_empty(){native_flush_output(&mut io.output)?;}
    if binary {return io.input.read_binary(None,line).map(ClassRead::Bytes).map_err(StandardInputError::native_message);}
    let mut value=String::new();io.input.read_text_into(&mut value,None,line).map_err(StandardInputError::native_message)?;
    if builtin_input {
        if value.is_empty(){return Err("EOFError: EOF when reading a line".into());}
        if value.ends_with('\n'){value.pop();}
    }
    Ok(ClassRead::Text(value))
}
enum ClassRead {Text(String),Bytes(Vec<u8>)}
fn class_read_text(scope:&ClassScope,line:bool,builtin_input:bool)->Result<String,String> {
    match class_read(scope,false,line,builtin_input)?{ClassRead::Text(value)=>Ok(value),_=>unreachable!()}
}
fn class_read_bytes(scope:&ClassScope,line:bool)->Result<Vec<u8>,String> {
    match class_read(scope,true,line,false)?{ClassRead::Bytes(value)=>Ok(value),_=>unreachable!()}
}
fn class_parse_text(value:&str)->Result<NativeInt,String> {
    native_parse_integer(value).map_err(|_|format!("ValueError: invalid literal for int() with base 10: {:.200}",text_repr_str(value)))
}
fn class_parse_bytes(value:&[u8])->Result<NativeInt,String> {
    native_parse_bytes_integer(value).map_err(|_|format!("ValueError: invalid literal for int() with base 10: {:.200}",text_repr_bytes(value)))
}
fn class_split_text(value:&str)->ClassList<String> {
    class_list(value.split(native_space).filter(|word|!word.is_empty()).map(str::to_owned).collect())
}
fn class_split_bytes(value:&[u8])->ClassList<Vec<u8>> {
    class_list(value.split(|byte|matches!(*byte,9..=13|32)).filter(|word|!word.is_empty()).map(<[u8]>::to_vec).collect())
}
fn class_string_add(mut left:String,right:&str)->Result<String,String> {
    left.try_reserve(right.len()).map_err(|_|"MemoryError: cannot allocate string".to_string())?;
    left.push_str(right);Ok(left)
}
fn class_string_repeat(value:&str,count:&NativeInt)->Result<String,String> {
    let count=class_repetition_count(count)?;
    let length=value.len().checked_mul(count).filter(|length|*length<=isize::MAX as usize).ok_or_else(||"OverflowError: repeated string is too long".to_string())?;
    let mut result=String::new();result.try_reserve(length).map_err(|_|"MemoryError: cannot allocate string".to_string())?;
    for _ in 0..count {result.push_str(value);}Ok(result)
}
fn class_string_get(value:&str,index:&NativeInt)->Result<String,String> {
    let index=class_index(index,value.chars().count()).map_err(|_|"IndexError: string index out of range".to_string())?;
    Ok(value.chars().nth(index).unwrap().to_string())
}
fn class_tuple_text(values:&[String])->String {
    let mut result="(".to_owned();result.push_str(&values.join(", "));
    if values.len()==1{result.push(',');}result.push(')');result
}

fn class_parse_words<T,F:Fn(&T)->Result<NativeInt,String>>(values:&ClassList<T>,count:Option<usize>,parse:F)->Result<Vec<NativeInt>,String> {
    let values=values.borrow();let limit=count.unwrap_or(values.len());let mut result=Vec::new();
    for index in 0..limit {
        let value=values.get(index).ok_or_else(||format!("ValueError: not enough values to unpack (expected {limit}, got {index})"))?;
        result.push(parse(value)?);
    }
    if count.is_some()&&values.len()>limit {parse(&values[limit])?;return Err(format!("ValueError: too many values to unpack (expected {limit})"));}
    Ok(result)
}
fn class_strip_bytes(value:&[u8])->Vec<u8> {
    let start=value.iter().position(|byte|!matches!(*byte,9..=13|32)).unwrap_or(value.len());
    let end=value.iter().rposition(|byte|!matches!(*byte,9..=13|32)).map(|index|index+1).unwrap_or(start);
    value[start..end].to_vec()
}
trait ClassDisplay {
    fn class_str(&self)->String;
    fn class_repr(&self)->String {self.class_str()}
}
impl ClassDisplay for NativeInt {fn class_str(&self)->String{self.to_string()}}
impl ClassDisplay for NativeScalar {fn class_str(&self)->String{self.to_string()}}
impl PartialEq for NativeScalar {fn eq(&self,other:&Self)->bool{self.clone().integer()==other.clone().integer()}}
impl ClassDisplay for bool {fn class_str(&self)->String{if *self{"True"}else{"False"}.to_owned()}}
impl ClassDisplay for () {fn class_str(&self)->String{"None".to_owned()}}
impl ClassDisplay for String {
    fn class_str(&self)->String{self.clone()}
    fn class_repr(&self)->String{text_repr_str(self)}
}
impl ClassDisplay for Vec<u8> {fn class_str(&self)->String{text_repr_bytes(self)}}
impl<T:ClassDisplay> ClassDisplay for ClassList<T> {
    fn class_str(&self)->String {
        let values=self.borrow();let mut result="[".to_owned();
        for(index,value)in values.iter().enumerate(){if index!=0{result.push_str(", ");}result.push_str(&value.class_repr());}
        result.push(']');result
    }
}
