"""Native MT19937 recurrence and exact structural random-range operations."""


FIXED_RANGE_LEN = r'''fn class_random_range_len(range:&ClassRange)->Result<usize,String>{
 let (start,stop,step)=(range.start as i128,range.stop as i128,range.step as i128);
 let distance=if step>0&&start<stop{(stop as u128).wrapping_sub(start as u128)}
              else if step<0&&start>stop{(start as u128).wrapping_sub(stop as u128)}
              else{return Ok(0);};
 let count=1+(distance-1)/step.unsigned_abs();
 // len(population) raises when the length does not fit a Py_ssize_t.
 if count>isize::MAX as u128{return Err("OverflowError: Python int too large to convert to C ssize_t".to_owned());}
 Ok(count as usize)
}'''

# len(range) with arbitrary-precision bounds; CPython's len() raises when it
# does not fit a Py_ssize_t.
BIG_RANGE_LEN = r'''fn class_random_range_len(range:&ClassRange)->Result<usize,String>{
 let zero=Int::from_i128(0);let one=Int::from_i128(1);
 let span=if !range.step.is_negative(){range.stop.exact_add(&range.start.exact_neg())}else{range.start.exact_add(&range.stop.exact_neg())};
 if span.is_negative()||span.is_zero(){return Ok(0);}
 let step=if range.step.is_negative(){range.step.exact_neg()}else{range.step.clone()};
 let (count,_)=span.exact_add(&step).exact_add(&one.exact_neg()).divmod(&step)?;
 let _=zero;
 count.to_usize().filter(|&n|n<=isize::MAX as usize).ok_or_else(||"OverflowError: Python int too large to convert to C ssize_t".to_owned())
}'''


def runtime(model):
    if not getattr(model,'native_random_required',False):return ''
    from .native_random_counts import RUST as SAMPLE_COUNTS
    sample_counts=SAMPLE_COUNTS if getattr(model,'native_random_counts_required',False) else ''
    from_native='value.clone()'if model.integer=='bigint'else'Int::exact_small(*value as i128)'
    to_native='value'if model.integer=='bigint'else'value.normalized().to_i128().expect("normalized random integer")as NativeInt'
    return (r'''
struct ClassRandomMt{words:[u32;624],position:usize,gauss_next:Option<f64>}
impl ClassRandomMt{
 fn from_keys(keys:&[u32])->Self{
  let mut result=Self{words:[0;624],position:624,gauss_next:None};result.words[0]=19650218;
  for index in 1..624{let previous=result.words[index-1];result.words[index]=(previous^(previous>>30)).wrapping_mul(1812433253).wrapping_add(index as u32);}
  let mut position=1_usize;let mut key=0_usize;
  for _ in 0..624.max(keys.len()){
   let previous=result.words[position-1];let mixed=(previous^(previous>>30)).wrapping_mul(1664525);
   result.words[position]=(result.words[position]^mixed).wrapping_add(keys[key]).wrapping_add(key as u32);
   position+=1;key+=1;if position==624{result.words[0]=result.words[623];position=1;}if key==keys.len(){key=0;}
  }
  for _ in 0..623{
   let previous=result.words[position-1];let mixed=(previous^(previous>>30)).wrapping_mul(1566083941);
   result.words[position]=(result.words[position]^mixed).wrapping_sub(position as u32);
   position+=1;if position==624{result.words[0]=result.words[623];position=1;}
  }
  result.words[0]=0x80000000;result
 }
 fn integer(value:&Int)->Self{
  let magnitude=value.magnitude();if magnitude.is_empty(){Self::from_keys(&[0])}else{Self::from_keys(&magnitude)}
 }
 fn entropy()->Self{
  use std::io::Read as _;
  let mut bytes=[0_u8;2496];
  if std::fs::File::open("/dev/urandom").and_then(|mut input|input.read_exact(&mut bytes)).is_ok(){
   let mut keys=[0_u32;624];for(index,chunk)in bytes.chunks_exact(4).enumerate(){keys[index]=u32::from_ne_bytes([chunk[0],chunk[1],chunk[2],chunk[3]]);}return Self::from_keys(&keys);
  }
  let now=std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap_or_else(|error|error.duration()).as_nanos();
  let tick=std::time::Instant::now();std::hint::spin_loop();let monotonic=tick.elapsed().as_nanos();
  Self::from_keys(&[now as u32,(now>>32)as u32,std::process::id(),monotonic as u32,(monotonic>>32)as u32])
 }
 fn word(&mut self)->u32{
  if self.position==624{
   for index in 0..624{let combined=(self.words[index]&0x80000000)|(self.words[(index+1)%624]&0x7fffffff);self.words[index]=self.words[(index+397)%624]^(combined>>1)^if combined&1==0{0}else{0x9908b0df};}
   self.position=0;
  }
  let mut value=self.words[self.position];self.position+=1;value^=value>>11;value^=(value<<7)&0x9d2c5680;value^=(value<<15)&0xefc60000;value^=value>>18;value
 }
 fn bits(&mut self,count:u64)->Result<Int,String>{
  if count==0{return Ok(Int::exact_small(0));}
  if count<=32{return Ok(Int::exact_small((self.word()>>(32-count)as u32)as i128));}
  if count<(i128::BITS as u64){
   let words=(count-1)/32+1;let mut value=0_u128;
   for index in 0..words{let mut word=self.word();if index+1==words&&count%32!=0{word>>=32-(count%32)as u32;}value|=(word as u128)<<(index*32)as u32;}
   return Ok(Int::exact_small(value as i128));
  }
  let length=(count-1)/32+1;
  if length>(isize::MAX as u64)/4{return Err("MemoryError".to_owned());}
  let length=usize::try_from(length).map_err(|_|"MemoryError".to_owned())?;let mut digits=Vec::<u32>::new();digits.try_reserve_exact(length).map_err(|_|"MemoryError".to_owned())?;
  for index in 0..length{let mut word=self.word();if index+1==length&&count%32!=0{word>>=32-(count%32)as u32;}digits.push(word);}
  Ok(Int::exact_parts(false,digits))
 }
 fn below(&mut self,upper:&Int)->Result<Int,String>{
  let bits=u64::try_from(upper.bit_length()).map_err(|_|"OverflowError: Python int too large for C uint64_t".to_owned())?;
  loop{let value=self.bits(bits)?;if value.cmp(upper)==std::cmp::Ordering::Less{return Ok(value);}}
 }
 fn random(&mut self)->f64{let high=self.word()>>5;let low=self.word()>>6;((high as f64)*67108864.0+(low as f64))*(1.0/9007199254740992.0)}
}
// The module functions share the hidden global Random instance; every
// random.Random() object owns its own MT state.
type ClassRandomStream=Rc<RefCell<Option<ClassRandomMt>>>;
thread_local!{static CLASS_RANDOM_STREAM:ClassRandomStream=Rc::new(RefCell::new(None));}
fn class_random_global()->ClassRandomStream{CLASS_RANDOM_STREAM.with(|stream|stream.clone())}
fn class_random_with_stream<T,F>(stream:&ClassRandomStream,operation:F)->Result<T,String>where F:FnOnce(&mut ClassRandomMt)->Result<T,String>{
 let mut state=stream.borrow_mut();if state.is_none(){*state=Some(ClassRandomMt::entropy());}operation(state.as_mut().expect("initialized MT stream"))
}
fn class_random_from_native(value:&NativeInt)->Int{__FROM_NATIVE__}
fn class_random_to_native(value:Int)->NativeInt{__TO_NATIVE__}
fn class_random_seed_integer(stream:&ClassRandomStream,value:&NativeInt)->Result<(),String>{*stream.borrow_mut()=Some(ClassRandomMt::integer(&class_random_from_native(value)));Ok(())}
fn class_random_seed_none(stream:&ClassRandomStream)->Result<(),String>{*stream.borrow_mut()=Some(ClassRandomMt::entropy());Ok(())}
fn class_random_bits(stream:&ClassRandomStream,count:&NativeInt)->Result<NativeInt,String>{
 let count=class_random_from_native(count);if count.is_negative(){return Err("ValueError: Cannot convert negative int".to_owned());}
 let count=count.to_i128().and_then(|value|u64::try_from(value).ok()).ok_or_else(||"OverflowError: Python int too large for C uint64_t".to_owned())?;
 class_random_with_stream(stream,|state|state.bits(count).map(class_random_to_native))
}
// Lib/random.py randbytes: getrandbits(n * 8).to_bytes(n, 'little'); words fill from the
// least significant end and a partial last word keeps its high bits.
fn class_random_bytes(stream:&ClassRandomStream,count:&NativeInt)->Result<Vec<u8>,String>{
 let count=class_random_from_native(count);if count.is_negative(){return Err("ValueError: Cannot convert negative int".to_owned());}
 let count=count.to_i128().and_then(|value|usize::try_from(value).ok()).filter(|value|value.checked_mul(8).is_some()).ok_or_else(||"OverflowError: Python int too large for C uint64_t".to_owned())?;
 class_random_with_stream(stream,|state|{
  let mut out=Vec::new();out.try_reserve_exact(count).map_err(|_|"MemoryError".to_owned())?;
  let mut remaining=count*8;
  while remaining>0{let mut word=state.word();if remaining<32{word>>=32-remaining;}for byte in word.to_le_bytes(){if out.len()<count{out.push(byte);}}remaining=remaining.saturating_sub(32);}
  Ok(out)
 })
}
fn class_random_state(stream:&ClassRandomStream)->Result<(Vec<u32>,Option<f64>),String>{
 class_random_with_stream(stream,|state|{let mut words=state.words.to_vec();words.push(state.position as u32);Ok((words,state.gauss_next))})
}
// Random.setstate: version 3 (or 2, reduced modulo 2**32) stores gauss_next first, then
// random_setstate validates the size, converts each word with PyLong_AsUnsignedLong
// (truncated to 32 bits) and checks the index.
fn class_random_setstate(stream:&ClassRandomStream,version:&NativeInt,mut words:Vec<Int>,gauss:Option<f64>)->Result<(),String>{
 let version=class_random_from_native(version);
 let three=version==Int::from_i128(3);let two=version==Int::from_i128(2);
 if !three&&!two{return Err(format!("ValueError: state with version {} passed to Random.setstate() of version 3",version));}
 class_random_with_stream(stream,|state|{state.gauss_next=gauss;Ok(())})?;
 if two{let modulus=Int::from_i128(1_i128<<32);for word in words.iter_mut(){*word=word.divmod(&modulus)?.1;}}
 if words.len()!=625{return Err("ValueError: state vector is the wrong size".to_owned());}
 let mut converted=[0_u32;624];
 for index in 0..624{
  let word=&words[index];
  if word.is_negative(){return Err("OverflowError: can't convert negative int to unsigned".to_owned());}
  let value=word.to_i128().and_then(|value|u64::try_from(value).ok()).ok_or_else(||"OverflowError: Python int too large to convert to C unsigned long".to_owned())?;
  converted[index]=value as u32;
 }
 let position=words[624].to_i128().and_then(|value|i64::try_from(value).ok()).ok_or_else(||"OverflowError: Python int too large to convert to C long".to_owned())?;
 if position<0||position>624{return Err("ValueError: invalid state".to_owned());}
 class_random_with_stream(stream,|state|{state.words=converted;state.position=position as usize;Ok(())})
}
fn class_random_sha512(data:&[u8])->[u8;64]{
 const K:[u64;80]=[0x428a2f98d728ae22,0x7137449123ef65cd,0xb5c0fbcfec4d3b2f,0xe9b5dba58189dbbc,0x3956c25bf348b538,0x59f111f1b605d019,0x923f82a4af194f9b,0xab1c5ed5da6d8118,
  0xd807aa98a3030242,0x12835b0145706fbe,0x243185be4ee4b28c,0x550c7dc3d5ffb4e2,0x72be5d74f27b896f,0x80deb1fe3b1696b1,0x9bdc06a725c71235,0xc19bf174cf692694,
  0xe49b69c19ef14ad2,0xefbe4786384f25e3,0x0fc19dc68b8cd5b5,0x240ca1cc77ac9c65,0x2de92c6f592b0275,0x4a7484aa6ea6e483,0x5cb0a9dcbd41fbd4,0x76f988da831153b5,
  0x983e5152ee66dfab,0xa831c66d2db43210,0xb00327c898fb213f,0xbf597fc7beef0ee4,0xc6e00bf33da88fc2,0xd5a79147930aa725,0x06ca6351e003826f,0x142929670a0e6e70,
  0x27b70a8546d22ffc,0x2e1b21385c26c926,0x4d2c6dfc5ac42aed,0x53380d139d95b3df,0x650a73548baf63de,0x766a0abb3c77b2a8,0x81c2c92e47edaee6,0x92722c851482353b,
  0xa2bfe8a14cf10364,0xa81a664bbc423001,0xc24b8b70d0f89791,0xc76c51a30654be30,0xd192e819d6ef5218,0xd69906245565a910,0xf40e35855771202a,0x106aa07032bbd1b8,
  0x19a4c116b8d2d0c8,0x1e376c085141ab53,0x2748774cdf8eeb99,0x34b0bcb5e19b48a8,0x391c0cb3c5c95a63,0x4ed8aa4ae3418acb,0x5b9cca4f7763e373,0x682e6ff3d6b2b8a3,
  0x748f82ee5defb2fc,0x78a5636f43172f60,0x84c87814a1f0ab72,0x8cc702081a6439ec,0x90befffa23631e28,0xa4506cebde82bde9,0xbef9a3f7b2c67915,0xc67178f2e372532b,
  0xca273eceea26619c,0xd186b8c721c0c207,0xeada7dd6cde0eb1e,0xf57d4f7fee6ed178,0x06f067aa72176fba,0x0a637dc5a2c898a6,0x113f9804bef90dae,0x1b710b35131c471b,
  0x28db77f523047d84,0x32caab7b40c72493,0x3c9ebe0a15c9bebc,0x431d67c49c100d4c,0x4cc5d4becb3e42b6,0x597f299cfc657e2a,0x5fcb6fab3ad6faec,0x6c44198c4a475817];
 let mut h:[u64;8]=[0x6a09e667f3bcc908,0xbb67ae8584caa73b,0x3c6ef372fe94f82b,0xa54ff53a5f1d36f1,0x510e527fade682d1,0x9b05688c2b3e6c1f,0x1f83d9abfb41bd6b,0x5be0cd19137e2179];
 let mut message=data.to_vec();message.push(0x80);while message.len()%128!=112{message.push(0);}
 message.extend_from_slice(&((data.len() as u128)*8).to_be_bytes());
 for block in message.chunks_exact(128){
  let mut w=[0u64;80];
  for index in 0..16{let mut bytes=[0u8;8];bytes.copy_from_slice(&block[index*8..index*8+8]);w[index]=u64::from_be_bytes(bytes);}
  for index in 16..80{let s0=w[index-15].rotate_right(1)^w[index-15].rotate_right(8)^(w[index-15]>>7);let s1=w[index-2].rotate_right(19)^w[index-2].rotate_right(61)^(w[index-2]>>6);w[index]=w[index-16].wrapping_add(s0).wrapping_add(w[index-7]).wrapping_add(s1);}
  let (mut a,mut b,mut c,mut d,mut e,mut f,mut g,mut hh)=(h[0],h[1],h[2],h[3],h[4],h[5],h[6],h[7]);
  for index in 0..80{
   let t1=hh.wrapping_add(e.rotate_right(14)^e.rotate_right(18)^e.rotate_right(41)).wrapping_add((e&f)^(!e&g)).wrapping_add(K[index]).wrapping_add(w[index]);
   let t2=(a.rotate_right(28)^a.rotate_right(34)^a.rotate_right(39)).wrapping_add((a&b)^(a&c)^(b&c));
   hh=g;g=f;f=e;e=d.wrapping_add(t1);d=c;c=b;b=a;a=t1.wrapping_add(t2);
  }
  for (slot,value) in h.iter_mut().zip([a,b,c,d,e,f,g,hh]){*slot=slot.wrapping_add(value);}
 }
 let mut out=[0u8;64];for index in 0..8{out[index*8..index*8+8].copy_from_slice(&h[index].to_be_bytes());}out
}
// init_by_array keys of a non-negative integer: 32-bit words, least significant first.
fn class_random_keys_be(bytes:&[u8])->Vec<u32>{
 let mut keys:Vec<u32>=bytes.rchunks(4).map(|chunk|{let mut word=[0u8;4];word[4-chunk.len()..].copy_from_slice(chunk);u32::from_be_bytes(word)}).collect();
 while keys.len()>1&&*keys.last().unwrap()==0{keys.pop();}
 if keys.is_empty(){keys.push(0);}
 keys
}
// random.seed(str/bytes, version): version 2 appends the SHA-512 digest and reads the
// bytes as a big-endian integer; version 1 hashes the code points (latin-1 for bytes).
fn class_random_mt_text(points:&[u32],bytes:&[u8],version:&NativeInt)->Result<ClassRandomMt,String>{
 let version=class_random_from_native(version);
 if version==Int::from_i128(2){
  let mut data=bytes.to_vec();data.extend_from_slice(&class_random_sha512(bytes));
  return Ok(ClassRandomMt::from_keys(&class_random_keys_be(&data)));
 }
 if version==Int::from_i128(1){
  let mut x:u64=match points.first(){Some(first)=>(*first as u64)<<7,None=>0};
  for point in points{x=1000003u64.wrapping_mul(x)^(*point as u64);}
  x^=points.len() as u64;
  return Ok(ClassRandomMt::from_keys(&class_random_keys_be(&x.to_be_bytes())));
 }
 Err("NotImplementedError: this seed version seeds from the per-process randomized str/bytes hash".to_owned())
}
// random_seed for a float: hash(value) cast to size_t.
fn class_random_mt_float(value:f64)->Result<ClassRandomMt,String>{
 if value.is_nan(){return Err("NotImplementedError: a NaN seed uses the identity-based NaN hash".to_owned());}
 let hash:i64=if value.is_infinite(){if value>0.0{314159}else{-314159}}else{
  let bits=value.to_bits();let exponent=((bits>>52)&2047)as i32;
  let mantissa=(bits&((1u64<<52)-1))|if exponent==0{0}else{1u64<<52};
  if mantissa==0{0}else{
   let power=if exponent==0{-1074}else{exponent-1023-52};let shift=power.rem_euclid(61)as u32;
   let magnitude=(((mantissa as u128)<<shift)%2305843009213693951u128)as i64;
   let signed=if value.is_sign_negative(){-magnitude}else{magnitude};if signed==-1{-2}else{signed}
  }
 };
 Ok(ClassRandomMt::from_keys(&class_random_keys_be(&(hash as u64).to_be_bytes())))
}
fn class_random_float(stream:&ClassRandomStream)->Result<f64,String>{class_random_with_stream(stream,|state|Ok(state.random()))}
fn class_random_uniform(stream:&ClassRandomStream,a:f64,b:f64)->Result<f64,String>{class_random_with_stream(stream,|state|Ok(a+(b-a)*state.random()))}
// Lib/random.py: -log(1.0 - random()) / lambd; a zero rate divides a float by zero.
fn class_random_expovariate(stream:&ClassRandomStream,lambd:f64)->Result<f64,String>{class_random_with_stream(stream,|state|{let value=-(1.0-state.random()).ln();if lambd==0.0{return Err("ZeroDivisionError: division by zero".to_owned());}Ok(value/lambd)})}
// Random.gauss keeps the second Box-Muller value for the next call; seeding clears it.
fn class_random_gauss(stream:&ClassRandomStream,mu:f64,sigma:f64)->Result<f64,String>{
 class_random_with_stream(stream,|state|{
  let z=match state.gauss_next.take(){Some(z)=>z,None=>{
   let x2pi=state.random()*std::f64::consts::TAU;let g2rad=(-2.0*(1.0-state.random()).ln()).sqrt();
   state.gauss_next=Some(x2pi.sin()*g2rad);x2pi.cos()*g2rad}};
  Ok(mu+z*sigma)
 })
}
fn class_random_choices(stream:&ClassRandomStream,n:usize,k:i128,weights:Option<Vec<f64>>,cumulative:bool)->Result<Vec<usize>,String>{
 let count=if k<0{0}else{usize::try_from(k).map_err(|_|"MemoryError".to_owned())?};
 class_random_with_stream(stream,|state|{
  let mut chosen=Vec::new();chosen.try_reserve(count).map_err(|_|"MemoryError".to_owned())?;
  match weights{
   None=>{
    for _ in 0..count{
     let index=(state.random()*n as f64).floor()as usize;
     if index>=n{return Err("IndexError: list index out of range".to_owned());}
     chosen.push(index);
    }
   }
   Some(mut weights)=>{
    if !cumulative{let mut total=0.0_f64;for weight in weights.iter_mut(){total+=*weight;*weight=total;}}
    if weights.len()!=n{return Err("ValueError: The number of weights does not match the population".to_owned());}
    let total=match weights.last(){Some(total)=>*total+0.0,None=>return Err("IndexError: list index out of range".to_owned())};
    if total<=0.0{return Err("ValueError: Total of weights must be greater than zero".to_owned());}
    if !total.is_finite(){return Err("ValueError: Total of weights must be finite".to_owned());}
    let last=n-1;
    for _ in 0..count{let point=state.random()*total;chosen.push(weights[..last].partition_point(|&weight|weight<=point));}
   }
  }
  Ok(chosen)
 })
}
fn class_random_range_one(stream:&ClassRandomStream,stop:&Int)->Result<NativeInt,String>{
 if stop.is_negative()||stop.is_zero(){return Err("ValueError: empty range for randrange()".to_owned());}
 class_random_with_stream(stream,|state|state.below(stop).map(class_random_to_native))
}
// random.choice(): _randbelow(len(seq)) selects the index of a non-empty sequence.
fn class_random_index(stream:&ClassRandomStream,length:usize)->Result<usize,String>{
 if length==0{return Err("IndexError: Cannot choose from an empty sequence".to_owned());}
 class_random_with_stream(stream,|state|state.below(&Int::exact_small(length as i128))?.to_usize().ok_or_else(||"RuntimeError: random index escaped its exact range".to_owned()))
}
fn class_random_range_step<F>(stream:&ClassRandomStream,start:&Int,stop:&Int,step:&Int,message:F)->Result<NativeInt,String>where F:FnOnce(bool)->String{
 let width=stop.exact_add(&start.exact_neg());
 if step.to_i128()==Some(1){
  if width.is_negative()||width.is_zero(){return Err(message(false));}
  return class_random_with_stream(stream,|state|state.below(&width).map(|offset|class_random_to_native(start.exact_add(&offset))));
 }
 if step.is_zero(){return Err("ValueError: zero step for randrange()".to_owned());}
 let adjustment=if step.is_negative(){Int::exact_small(1)}else{Int::exact_small(-1)};
 let number=width.exact_add(step).exact_add(&adjustment).exact_divmod(step)?.0;
 if number.is_zero()||number.is_negative(){return Err(message(true));}
 class_random_with_stream(stream,|state|state.below(&number).map(|offset|class_random_to_native(start.exact_add(&step.exact_mul(&offset)))))
}
fn class_random_randint(stream:&ClassRandomStream,lower:&Int,upper:&Int)->Result<NativeInt,String>{
 if upper.cmp(lower)==std::cmp::Ordering::Less{return Err(format!("ValueError: empty range in randint({}, {})",lower,upper));}
 let width=upper.exact_add(&lower.exact_neg()).exact_add(&Int::exact_small(1));
 class_random_with_stream(stream,|state|state.below(&width).map(|offset|class_random_to_native(lower.exact_add(&offset))))
}
'''+(BIG_RANGE_LEN if model.integer=='bigint'else FIXED_RANGE_LEN)+r'''
// Random.sample (Lib/random.py): the chosen population indices, in order.
fn class_random_sample_indices(stream:&ClassRandomStream,n:usize,k:i128)->Result<Vec<usize>,String>{
 if k<0||k>n as i128{return Err("ValueError: Sample larger than population or is negative".to_owned());}
 let k=k as usize;
 let mut setsize:u128=21;
 if k>5{setsize+=4u128.pow(((((k*3) as f64).ln()/(4.0f64).ln()).ceil()) as u32);}
 class_random_with_stream(stream,|state|{
  let mut below=|limit:usize|->Result<usize,String>{state.below(&Int::exact_small(limit as i128))?.to_usize().ok_or_else(||"RuntimeError: random index escaped its exact range".to_owned())};
  let mut result=Vec::with_capacity(k);
  if (n as u128)<=setsize{
   let mut pool:Vec<usize>=(0..n).collect();
   for i in 0..k{let j=below(n-i)?;result.push(pool[j]);pool[j]=pool[n-i-1];}
  }else{
   let mut selected=std::collections::HashSet::new();
   for _ in 0..k{let mut j=below(n)?;while selected.contains(&j){j=below(n)?;}selected.insert(j);result.push(j);}
  }
  Ok(result)
 })
}
fn class_random_shuffle_immutable(stream:&ClassRandomStream,length:usize,name:&str)->Result<(),String>{
 if length<2{return Ok(());}
 class_random_with_stream(stream,|state|{let limit=Int::exact_small(length as i128);state.below(&limit)?;Ok(())})?;
 Err(format!("TypeError: '{}' object does not support item assignment",name))
}
fn class_random_shuffle<T>(stream:&ClassRandomStream,values:&mut[T])->Result<(),String>{
 class_random_with_stream(stream,|state|{for index in(1..values.len()).rev(){let limit=Int::exact_small((index+1)as i128);let selected=state.below(&limit)?.to_usize().ok_or_else(||"RuntimeError: random index escaped its exact range".to_owned())?;values.swap(index,selected);}Ok(())})
}
''').replace('__FROM_NATIVE__',from_native).replace('__TO_NATIVE__',to_native)+sample_counts
