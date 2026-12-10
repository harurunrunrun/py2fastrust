"""Clock and sleep functions of the ``time`` module (Modules/timemodule.c, CPython 3.14).

``time()`` reads the system real-time clock and converts its nanosecond count
to float seconds as ``_PyTime_AsSecondsDouble`` does: exact division when the
count is a whole number of seconds, otherwise ``ns / 1e9``. ``monotonic()`` and
``perf_counter()`` read the monotonic clock; Python leaves their reference
point undefined, so the native clock measures from a process-wide origin and
only differences are meaningful, as in CPython. The ``*_ns`` variants return
the same readings as integers. ``process_time()`` reads the process CPU-time
clock with clock_gettime(CLOCK_PROCESS_CPUTIME_ID), as py_process_time does on
Linux and macOS. ``sleep(secs)`` converts its argument with the
``_PyTime_FromSecondsObject`` rules (round away from zero, 64-bit nanosecond
range) before checking the sign, then suspends the thread.

CPython 3.14.7 changed Python/pytime.c so that both the integer and the float
overflow raise "timestamp out of range for C PyTime_t"; 3.14.0-3.14.6 report
"timestamp too large to convert to C PyTime_t" and "timestamp out of range for
platform time_t". The generated messages follow the CPython build running the
converter, like the rest of its builtin-module facts.
"""
from dataclasses import dataclass
import sys

CLOCKS = {'time': 'class_time_realtime_ns()', 'monotonic': 'class_time_monotonic_ns()', 'perf_counter': 'class_time_monotonic_ns()',
          'process_time': 'class_time_process_ns()'}
NAMES = frozenset(CLOCKS) | frozenset(name + '_ns' for name in CLOCKS) | {'sleep', 'gmtime', 'get_clock_info'}
UTC_FIELDS = ('tm_year', 'tm_mon', 'tm_mday', 'tm_hour', 'tm_min', 'tm_sec', 'tm_wday', 'tm_yday', 'tm_isdst')


@dataclass(frozen=True)
class TimeMetadata:
    _native_time_metadata = True
    _native_reference_cloneable = True
    _native_stored_reference = True
    _native_kind_tag: str
    _native_python_type_name: str
    rust: str

    @property
    def _native_python_name(self):
        return self._native_python_type_name


CLOCK_INFO = TimeMetadata('clock_info', 'types.SimpleNamespace', 'ClassClockInfo')
UTC_TIME = TimeMetadata('utc_time', 'time.struct_time', 'ClassUtcTime')


@dataclass
class TimeCall:
    result: object
    error: str | None = None


def _binding(name, positional, keywords):
    count = len(positional)
    if name in {'gmtime', 'get_clock_info'}:
        if keywords:
            return f'TypeError: {name}() takes no keyword arguments'
        if name == 'gmtime' and count > 1:
            return f'TypeError: gmtime() takes at most 1 argument ({count} given)'
        if name == 'get_clock_info' and count != 1:
            return f'TypeError: get_clock_info() takes exactly 1 argument ({count} given)'
        return None
    if keywords:
        return 'TypeError: time.' + name + '() takes no keyword arguments'
    if name == 'sleep':
        if len(positional) != 1:
            return 'TypeError: time.sleep() takes exactly one argument (' + str(len(positional)) + ' given)'
    elif positional:
        return 'TypeError: time.' + name + '() takes no arguments (' + str(len(positional)) + ' given)'
    return None


class TimeAdapter:
    NAMES = NAMES
    TYPES = frozenset()

    @staticmethod
    def member_type_name(name):
        return 'builtin_function_or_method'

    @staticmethod
    def analyze(model, plan, node, identity, metadata, positional, keywords, environment, *, factory):
        from .native_classes import ClassUnsupported, shape, domain
        from .native_types import EMPTY, EmptyType, alternatives
        name = identity.name
        failure = _binding(name, positional, keywords)
        if failure:
            return TimeCall(factory(EMPTY), failure)
        if name == 'get_clock_info':
            model.native_clock_info_required = True
            return TimeCall(factory(CLOCK_INFO))
        if name == 'gmtime':
            for kind in alternatives(shape(positional[0])) if positional else ():
                if domain(kind) == 'object':
                    raise ClassUnsupported(node, 'time.gmtime() with a source instance needs its __index__ conversion protocol; builtin integers and floats are implemented',
                                           types=(('seconds', kind),), proof='time.gmtime timestamp conversion')
            model.native_utc_time_required = True
            return TimeCall(factory(UTC_TIME))
        model.native_time_required = True
        if name == 'sleep':
            for kind in alternatives(shape(positional[0])):
                if kind is None or isinstance(kind, EmptyType) or kind in {'int', 'bool', 'int_bool', 'float', 'none', 'str', 'bytes'}:
                    continue
                if domain(kind) == 'object':
                    raise ClassUnsupported(node, 'time.sleep() with a source instance needs its __float__/__index__ conversion protocol; int and float durations are implemented',
                                           types=(('secs', kind),), proof='time.sleep duration conversion')
            return TimeCall(factory('none'))
        return TimeCall(factory('int' if name.endswith('_ns') else 'float'))

    @staticmethod
    def emit(emitter, node, identity, record, positional, keywords):
        from .native_classes import Expression, shape
        from .native import _string
        wanted = shape(record.result)
        if record.error:
            return Expression(emitter.at('Err::<' + emitter.rust_type(wanted) + ',String>(' + _string(record.error) + '.to_owned())', node), wanted)
        name = identity.name
        if name == 'sleep':
            return Expression(_sleep(emitter, node, positional[0]), wanted)
        if name == 'get_clock_info':
            return Expression(_clock_info(emitter, node, positional[0]), wanted)
        if name == 'gmtime':
            return Expression(_gmtime(emitter, node, positional[0] if positional else None), wanted)
        reading = CLOCKS[name.removesuffix('_ns')]
        if name.endswith('_ns'):
            if emitter.model.integer == 'bigint':
                return Expression('Int::exact_small(' + reading + ')', wanted)
            return Expression('((' + reading + ') as NativeInt)', wanted)
        return Expression('class_time_seconds(' + reading + ')', wanted)


def _sleep(emitter, node, value):
    from .native_classes import Expression
    from .native_unions import union_kind, project
    from .native_class_builtins import _type_name
    from .native_types import EmptyType

    def duration(kind, code):
        if isinstance(kind, EmptyType):
            return 'native_empty::<i64>(' + code + ')'
        if kind in {'int', 'bool', 'int_bool'}:
            number = emitter.number(Expression(code, kind))
            whole = '(' + number + ').clone().normalized().to_i128()' if emitter.model.integer == 'bigint' else 'Some((' + number + ') as i128)'
            return emitter.at('class_time_integer_timeout(' + whole + ')', node)
        if kind == 'float':
            return emitter.at('class_time_float_timeout(' + code + ')', node)
        message = 'format!("TypeError: \'{}\' object cannot be interpreted as an integer or float",' + _type_name(emitter, Expression(code, kind), node) + ')'
        return emitter.at('Err::<i64,String>(' + message + ')', node)
    nanoseconds = project(value.kind, value.code, duration) if union_kind(value.kind) else duration(value.kind, value.code)
    return emitter.at('class_time_sleep(' + nanoseconds + ')', node)


def _clock_info(emitter, node, value):
    from .native_classes import Expression
    from .native_class_builtins import _type_name
    from .native_types import EmptyType
    from .native_unions import project, union_kind

    def clock(kind, code):
        if isinstance(kind, EmptyType):
            return 'native_empty::<ClassClockInfo>(' + code + ')'
        if kind == 'str':
            return emitter.at('class_time_clock_info((' + code + ').as_str())', node)
        message = 'format!("TypeError: get_clock_info() argument 1 must be str, not {}",' + _type_name(emitter, Expression(code, kind), node) + ')'
        return emitter.at('Err::<ClassClockInfo,String>(' + message + ')', node)

    return project(value.kind, value.code, clock) if union_kind(value.kind) else clock(value.kind, value.code)


def _gmtime(emitter, node, value):
    from .native_classes import Expression
    from .native_class_builtins import _type_name
    from .native_float_identity import raw
    from .native_types import EmptyType
    from .native_unions import project, union_kind

    def seconds(kind, code):
        if isinstance(kind, EmptyType):
            return 'native_empty::<i64>(' + code + ')'
        if kind == 'none':
            return 'class_time_epoch_second()'
        if kind in {'int', 'bool', 'int_bool', 'wide'}:
            number = code if kind == 'wide' else emitter.number(Expression(code, kind))
            exact = kind == 'wide' or emitter.model.integer == 'bigint'
            whole = '(' + number + ').to_i128()' if exact else 'Some((' + number + ') as i128)'
            return emitter.at('class_time_timestamp(' + whole + ')', node)
        if kind == 'float':
            return emitter.at('class_time_float_timestamp(' + raw(emitter, Expression(code, kind)).code + ')', node)
        message = 'format!("TypeError: \'{}\' object cannot be interpreted as an integer",' + _type_name(emitter, Expression(code, kind), node) + ')'
        return emitter.at('Err::<i64,String>(' + message + ')', node)

    if value is None:
        timestamp = 'class_time_epoch_second()'
    elif union_kind(value.kind):
        timestamp = project(value.kind, value.code, seconds)
    else:
        timestamp = seconds(value.kind, value.code)
    return emitter.at('class_time_gmtime(' + timestamp + ')', node)


def analyze_attribute(model, plan, node, receiver):
    from .native_classes import ClassUnsupported, shape
    kind = shape(receiver)
    key = plan.index, id(node)
    if kind == CLOCK_INFO:
        valid = node.attr in {'monotonic', 'adjustable'}
        output = 'bool'
        protocol = 'time.get_clock_info clock metadata'
    elif kind == UTC_TIME:
        valid = node.attr in UTC_FIELDS or node.attr in {'tm_gmtoff', 'tm_zone'}
        output = 'str' if node.attr == 'tm_zone' else 'int'
        protocol = 'time.gmtime struct_time field'
    else:
        sites = getattr(model, 'time_attribute_sites', None)
        if sites is not None:
            sites.pop(key, None)
        return None
    if not valid:
        raise ClassUnsupported(node, f'{protocol} {node.attr!r} is not implemented', proof=protocol)
    model.__dict__.setdefault('time_attribute_sites', {})[key] = kind
    return model.cell(plan, node, output)


def emit_attribute(emitter, node):
    from .native_classes import Expression
    kind = getattr(emitter.model, 'time_attribute_sites', {}).get((emitter.plan.index, id(node)))
    if kind is None:
        return None
    before, value = emitter.capture(emitter.expression(node.value))
    if kind == CLOCK_INFO:
        code, tag = f'{value.code}.{node.attr}', 'bool'
    elif node.attr == 'tm_zone':
        code, tag = 'NativeText::from("GMT")', 'str'
    else:
        integer = '0i64' if node.attr == 'tm_gmtoff' else f'{value.code}.0[{UTC_FIELDS.index(node.attr)}]'
        code = f'Int::exact_small(({integer}) as i128)' if emitter.model.integer == 'bigint' else f'({integer}) as NativeInt'
        tag = 'int'
    return Expression('{' + before + code + '}', tag)


RUNTIME = r'''
fn class_time_realtime_ns()->i128 {
    match std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH){
        Ok(elapsed)=>elapsed.as_nanos() as i128,
        Err(error)=>-(error.duration().as_nanos() as i128),
    }
}

#[cfg(any(target_os="linux",target_os="macos"))]
fn class_time_process_ns()->i128 {
    #[repr(C)] struct ClassTimespec{seconds:i64,nanoseconds:i64}
    unsafe extern "C" { fn clock_gettime(clock:i32,value:*mut ClassTimespec)->i32; }
    const CLOCK:i32=if cfg!(target_os="macos"){12}else{2};
    let mut value=ClassTimespec{seconds:0,nanoseconds:0};
    let status=unsafe{clock_gettime(CLOCK,&mut value)};
    assert_eq!(status,0,"clock_gettime(CLOCK_PROCESS_CPUTIME_ID) failed");
    value.seconds as i128*1_000_000_000+value.nanoseconds as i128
}

fn class_time_monotonic_ns()->i128 {
    static ORIGIN:std::sync::OnceLock<std::time::Instant>=std::sync::OnceLock::new();
    ORIGIN.get_or_init(std::time::Instant::now).elapsed().as_nanos() as i128
}

fn class_time_seconds(nanoseconds:i128)->f64 {
    if nanoseconds%1_000_000_000==0{(nanoseconds/1_000_000_000) as f64}else{nanoseconds as f64/1e9}
}

fn class_time_integer_timeout(seconds:Option<i128>)->Result<i64,String> {
    seconds.and_then(|value|value.checked_mul(1_000_000_000)).and_then(|value|i64::try_from(value).ok())
        .ok_or_else(||"OverflowError: __INTEGER_OVERFLOW__".to_owned())
}

fn class_time_float_timeout(seconds:f64)->Result<i64,String> {
    if seconds.is_nan(){return Err("ValueError: Invalid value NaN (not a number)".to_owned());}
    let scaled=seconds*1e9;
    let rounded=if scaled>=0.0{scaled.ceil()}else{scaled.floor()};
    if !((i64::MIN as f64)<=rounded&&rounded< -(i64::MIN as f64)){
        return Err("OverflowError: __FLOAT_OVERFLOW__".to_owned());
    }
    Ok(rounded as i64)
}

fn class_time_sleep(nanoseconds:i64)->Result<(),String> {
    if nanoseconds<0{return Err("ValueError: sleep length must be non-negative".to_owned());}
    std::thread::sleep(std::time::Duration::from_nanos(nanoseconds as u64));
    Ok(())
}
'''


def overflow_messages(version=None):
    """(integer, float) overflow texts of _PyTime_FromSecondsObject for a CPython version."""
    if (version or sys.version_info)[:3] >= (3, 14, 7):
        return 'timestamp out of range for C PyTime_t', 'timestamp out of range for C PyTime_t'
    return 'timestamp too large to convert to C PyTime_t', 'timestamp out of range for platform time_t'


def runtime(model):
    pieces = []
    if getattr(model, 'native_time_required', False):
        integer, real = overflow_messages()
        pieces.append(RUNTIME.replace('__INTEGER_OVERFLOW__', integer).replace('__FLOAT_OVERFLOW__', real))
    if getattr(model, 'native_clock_info_required', False):
        pieces.append(CLOCK_INFO_RUNTIME)
    if getattr(model, 'native_utc_time_required', False):
        pieces.append(UTC_TIME_RUNTIME)
    return ''.join(pieces)


CLOCK_INFO_RUNTIME = r'''
#[derive(Clone,Debug)]
struct ClassClockInfo{monotonic:bool,adjustable:bool}
fn class_time_clock_info(name:&str)->Result<ClassClockInfo,String>{
    if name.as_bytes().contains(&0){return Err("ValueError: embedded null character".to_owned());}
    match name{
        "time"=>Ok(ClassClockInfo{monotonic:false,adjustable:true}),
        "monotonic"|"perf_counter"|"process_time"|"thread_time"=>Ok(ClassClockInfo{monotonic:true,adjustable:false}),
        _=>Err("ValueError: unknown clock".to_owned()),
    }
}
'''


# March-based Gregorian eras account for the leap day at the end of the year.
UTC_TIME_RUNTIME = r'''
#[derive(Clone,Debug)]
struct ClassUtcTime([i64;9]);
fn class_time_epoch_second()->i64{
    match std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH){
        Ok(elapsed)=>elapsed.as_secs() as i64,
        Err(error)=>-(error.duration().as_secs() as i64)-i64::from(error.duration().subsec_nanos()!=0),
    }
}
fn class_time_timestamp(value:Option<i128>)->Result<i64,String>{
    value.and_then(|value|i64::try_from(value).ok())
        .ok_or_else(||"OverflowError: timestamp out of range for platform time_t".to_owned())
}
fn class_time_float_timestamp(value:f64)->Result<i64,String>{
    if value.is_nan(){return Err("ValueError: Invalid value NaN (not a number)".to_owned());}
    let seconds=value.floor();
    if seconds>=i64::MIN as f64&&seconds< -(i64::MIN as f64){return Ok(seconds as i64);}
    Err("OverflowError: timestamp out of range for platform time_t".to_owned())
}
fn class_time_gmtime(seconds:i64)->Result<ClassUtcTime,String>{
    let days=seconds.div_euclid(86400);
    let clock=seconds.rem_euclid(86400);
    let shifted=days+719468;
    let era=shifted.div_euclid(146097);
    let day_of_era=shifted.rem_euclid(146097);
    let year_of_era=(day_of_era-day_of_era/1460+day_of_era/36524-day_of_era/146096)/365;
    let march_day=day_of_era-(365*year_of_era+year_of_era/4-year_of_era/100);
    let march_month=(5*march_day+2)/153;
    let day=march_day-(153*march_month+2)/5+1;
    let month=march_month+if march_month<10{3}else{-9};
    let year=era*400+year_of_era+i64::from(month<=2);
    if i32::try_from(year-1900).is_err(){
        return Err("OSError: [Errno 75] Value too large for defined data type".to_owned());
    }
    let starts=[0,31,59,90,120,151,181,212,243,273,304,334];
    let leap=year%4==0&&(year%100!=0||year%400==0);
    let year_day=starts[(month-1) as usize]+day+i64::from(month>2&&leap);
    Ok(ClassUtcTime([year as i32 as i64,month,day,clock/3600,clock/60%60,clock%60,(days+3).rem_euclid(7),year_day,0]))
}
'''
