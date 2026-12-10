"""Checked mutable u8 storage and Python bytearray structural operations."""


def runtime(model):
 if not getattr(model,'native_bytearray_required',False):return ''
 integer=lambda name:name+'.to_i128()'if model.integer=='bigint'else'Some(*'+name+' as i128)'
 result=(RUNTIME.replace('BYTEARRAY_NUMBER',integer('value'))
         .replace('BYTEARRAY_INDEX',integer('index'))
         .replace('BYTEARRAY_COUNT',integer('count')))
 if getattr(model,'native_bytearray_concat_array_required',False):result+=ARRAY_CONCAT_RUNTIME
 exported=getattr(model,'native_memoryview_required',False)
 storage='ClassExportedByteArray' if exported else 'RefCell<Vec<u8>>'
 constructor='ClassExportedByteArray::new(data)' if exported else 'RefCell::new(data)'
 check='class_bytearray_check_resize(owner)?;'
 checks={'CHECK_REPEAT_RESIZE':'if size!=base{'+check+'}',
         'CHECK_CONCAT_RESIZE':'if extra!=0{'+check+'}',
         'CHECK_SLICE_RESIZE':'if length!=data.len(){'+check+'}',
         'CHECK_BUFFER_RESIZE':check}
 for marker,code in checks.items():result=result.replace(marker,code if exported else '')
 return (result.replace('BYTEARRAY_STORAGE_TYPE',storage)
               .replace('BYTEARRAY_STORAGE_INIT',constructor)+(EXPORTED_STORAGE if exported else ''))


RUNTIME=r'''
#[derive(Clone)]
struct ClassByteArray(Rc<BYTEARRAY_STORAGE_TYPE>);
fn class_bytearray_new(data:Vec<u8>)->ClassByteArray{
 ClassByteArray(Rc::new(BYTEARRAY_STORAGE_INIT))
}
impl ClassDisplay for ClassByteArray{
 fn class_str(&self)->String{class_bytearray_repr(&self.0.borrow())}
}
fn class_bytearray_repr(data:&[u8])->String{
 use std::fmt::Write as _;
 let quote=if data.contains(&b'\'')&&!data.contains(&b'"'){b'"'}else{b'\''};
 let mut result=String::from("bytearray(b");result.push(quote as char);
 for &byte in data{match byte{
  b'\\'=>result.push_str("\\\\"),b'\''=>result.push_str("\\'"),
  b'\n'=>result.push_str("\\n"),b'\r'=>result.push_str("\\r"),b'\t'=>result.push_str("\\t"),
  byte if byte==quote=>{result.push('\\');result.push(byte as char);},
  32..=126=>result.push(byte as char),byte=>write!(&mut result,"\\x{byte:02x}").unwrap(),
 }}result.push(quote as char);result.push(')');result
}
fn class_bytearray_pack(value:&NativeInt)->Result<u8,String>{
 let value=BYTEARRAY_NUMBER.ok_or_else(||"ValueError: byte must be in range(0, 256)".to_owned())?;
 u8::try_from(value).map_err(|_|"ValueError: byte must be in range(0, 256)".to_owned())
}
fn class_bytearray_key(index:&NativeInt)->Result<isize,String>{
 BYTEARRAY_INDEX.and_then(|index|isize::try_from(index).ok()).ok_or_else(||"IndexError: cannot fit 'int' into an index-sized integer".to_owned())
}
fn class_bytearray_position(length:usize,index:isize)->Result<usize,String>{
 let position=if index<0{length as i128+index as i128}else{index as i128};
 if position<0||position>=length as i128{Err("IndexError: bytearray index out of range".to_owned())}else{Ok(position as usize)}
}
fn class_bytearray_get(owner:&ClassByteArray,index:isize)->Result<u8,String>{
 let data=owner.0.borrow();let position=class_bytearray_position(data.len(),index)?;Ok(data[position])
}
fn class_bytearray_set(owner:&ClassByteArray,index:isize,value:u8)->Result<(),String>{
 let mut data=owner.0.borrow_mut();let position=class_bytearray_position(data.len(),index)?;data[position]=value;Ok(())
}
fn class_bytearray_append(owner:&ClassByteArray,value:u8)->Result<(),String>{
 CHECK_BUFFER_RESIZE
 let mut data=owner.0.borrow_mut();data.try_reserve(1).map_err(|_|"MemoryError".to_owned())?;data.push(value);Ok(())
}
fn class_bytearray_repeat(owner:&ClassByteArray,count:&NativeInt,inplace:bool)->Result<ClassByteArray,String>{
 let count=BYTEARRAY_COUNT.and_then(|count|isize::try_from(count).ok()).ok_or_else(||"OverflowError: cannot fit 'int' into an index-sized integer".to_owned())?.max(0)as usize;
 let base=owner.0.borrow().len();let size=base.checked_mul(count).filter(|size|*size<=isize::MAX as usize).ok_or_else(||"MemoryError".to_owned())?;
 if inplace{
  CHECK_REPEAT_RESIZE
  let mut data=owner.0.borrow_mut();if count==0{data.clear();}else if base>0{data.try_reserve(size-base).map_err(|_|"MemoryError".to_owned())?;for _ in 1..count{data.extend_from_within(0..base);}}
  Ok(owner.clone())
 }else{
  let mut data=Vec::new();data.try_reserve(size).map_err(|_|"MemoryError".to_owned())?;if base>0{let input=owner.0.borrow();for _ in 0..count{data.extend_from_slice(&input);}}
  Ok(class_bytearray_new(data))
 }
}
fn class_bytearray_concat(owner:&ClassByteArray,input:&[u8],inplace:bool)->Result<ClassByteArray,String>{
 class_bytearray_concat_buffer(owner,input.len(),inplace,|data|data.extend_from_slice(input))
}
fn class_bytearray_concat_buffer(owner:&ClassByteArray,extra:usize,inplace:bool,append:impl FnOnce(&mut Vec<u8>))->Result<ClassByteArray,String>{
 if inplace{
  CHECK_CONCAT_RESIZE
  let mut data=owner.0.borrow_mut();
  data.try_reserve(extra).map_err(|_|"MemoryError".to_owned())?;
  append(&mut data);
  Ok(owner.clone())
 }else{
  let source=owner.0.borrow();
  let length=source.len().checked_add(extra).ok_or_else(||"MemoryError".to_owned())?;
  let mut data=Vec::new();
  data.try_reserve_exact(length).map_err(|_|"MemoryError".to_owned())?;
  data.extend_from_slice(&source);
  append(&mut data);
  Ok(class_bytearray_new(data))
 }
}
fn class_bytearray_resize(owner:&ClassByteArray,size:isize)->Result<(),String>{
 let length=usize::try_from(size).map_err(|_|format!("ValueError: Can only resize to positive sizes, got {}",size))?;
 let mut data=owner.0.borrow_mut();
 CHECK_SLICE_RESIZE
 let additional=length.saturating_sub(data.len());
 if additional!=0{data.try_reserve(additional).map_err(|_|"MemoryError".to_owned())?;}
 data.resize(length,0);
 Ok(())
}
fn class_bytearray_slice_assign(owner:&ClassByteArray,start:Option<i128>,stop:Option<i128>,step:Option<i128>,values:Vec<u8>)->Result<(),String>{
 let mut data=owner.0.borrow_mut();let indices=native_slice_indices(data.len(),start,stop,step)?;
 if step.unwrap_or(1)==1{
  let begin=usize::try_from(indices.cursor).expect("bounded forward slice");let end=begin.checked_add(indices.len()).expect("bounded slice endpoint");
  let length=data.len().checked_sub(indices.len()).and_then(|length|length.checked_add(values.len())).filter(|length|*length<=isize::MAX as usize).ok_or_else(||"MemoryError".to_owned())?;
  CHECK_SLICE_RESIZE
  if length>data.len(){let extra=length-data.len();data.try_reserve(extra).map_err(|_|"MemoryError".to_owned())?;}
  data.splice(begin..end,values);
 }else if values.is_empty(){
  CHECK_BUFFER_RESIZE
  // bytearray_ass_subscript deletes the selected items when nothing is assigned.
  let mut selected=vec![false;data.len()];for index in indices{selected[index]=true;}
  let mut position=0;data.retain(|_|{let keep=!selected[position];position+=1;keep});
 }else{
  if indices.len()!=values.len(){return Err(format!("ValueError: attempt to assign bytes of size {} to extended slice of size {}",values.len(),indices.len()));}
  for(index,value)in indices.zip(values){data[index]=value;}
 }
 Ok(())
}
'''


ARRAY_CONCAT_RUNTIME=r'''
fn class_bytearray_concat_array<T,const N:usize>(owner:&ClassByteArray,input:&[T],inplace:bool,encode:impl Fn(&T)->[u8;N])->Result<ClassByteArray,String>{
 let extra=input.len().checked_mul(N).ok_or_else(||"MemoryError".to_owned())?;
 class_bytearray_concat_buffer(owner,extra,inplace,|data|{
  for item in input{data.extend_from_slice(&encode(item));}
 })
}
'''


EXPORTED_STORAGE=r'''
struct ClassExportedByteArray{
 data:RefCell<Vec<u8>>,
 exports:std::cell::Cell<usize>,
}
impl ClassExportedByteArray{
 fn new(data:Vec<u8>)->Self{Self{data:RefCell::new(data),exports:std::cell::Cell::new(0)}}
}
impl std::ops::Deref for ClassExportedByteArray{
 type Target=RefCell<Vec<u8>>;
 fn deref(&self)->&Self::Target{&self.data}
}
fn class_bytearray_check_resize(owner:&ClassByteArray)->Result<(),String>{
 if owner.0.exports.get()!=0{Err("BufferError: Existing exports of data: object cannot be re-sized".to_owned())}else{Ok(())}
}
fn class_bytearray_delete_exported_item(owner:&ClassByteArray,index:Option<i128>)->Result<(),String>{
 let index=index.and_then(|value|isize::try_from(value).ok())
     .ok_or_else(||"IndexError: cannot fit 'int' into an index-sized integer".to_owned())?;
 let position=class_bytearray_position(owner.0.borrow().len(),index)?;
 class_bytearray_check_resize(owner)?;
 owner.0.borrow_mut().remove(position);
 Ok(())
}
'''
