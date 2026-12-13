"""fnmatch.fnmatch/fnmatchcase over builtin str, ported from CPython's pattern translation.

CPython translates the shell pattern into a regular expression (fnmatch._translate)
and compiles it with re; the runtime below performs the same translation into
tokens and parses each bracket expression the way re._parser reads a character
class, so ranges, negation, escaped hyphens and empty ranges behave identically.
POSIX os.path.normcase is the identity, so fnmatch equals fnmatchcase.
"""
from .native_linked_members import MemberCall


class FnmatchAdapter:
    NAMES = frozenset({'fnmatch', 'fnmatchcase'})

    @staticmethod
    def analyze(model, plan, node, identity, metadata, positional, keywords, environment, *, factory):
        from .native_classes import ClassUnsupported, shape
        from .native_types import alternatives
        if keywords or len(positional) != 2:
            raise ClassUnsupported(node, identity.name + '() needs exactly two positional arguments here (name, pat)',
                                   proof='fnmatch argument binding')
        for label, value in zip(('name', 'pat'), positional):
            kind = shape(value)
            if kind is None and not model.final:return MemberCall(factory('bool'))
            if any(part != 'str' for part in alternatives(kind)):
                raise ClassUnsupported(node, identity.name + '() is implemented for builtin str names and patterns; bytes patterns and other objects need their own matcher',
                                       types=((label, kind),), proof='fnmatch str operands')
        model.native_fnmatch_required = True
        return MemberCall(factory('bool'))

    @staticmethod
    def emit(emitter, node, identity, record, positional, keywords):
        from .native_classes import Expression
        name, pattern = positional
        return Expression(f'native_fnmatch(({name.code}).as_str(),({pattern.code}).as_str())', 'bool')


def runtime(model):
    return RUNTIME if getattr(model, 'native_fnmatch_required', False) else ''


RUNTIME = r'''
enum NativeGlob { Star, Any, Never, Char(char), Class(bool, Vec<(char, char)>) }

fn native_glob_class(stuff: Vec<(bool, char)>) -> NativeGlob {
    // re._parser character-class parsing of '[' + stuff + ']'.
    let mut tokens = stuff.into_iter().peekable();
    let negate = matches!(tokens.peek(), Some((false, '^')));
    if negate { tokens.next(); }
    let mut set = Vec::new();
    while let Some((_, first)) = tokens.next() {
        if matches!(tokens.peek(), Some((false, '-'))) {
            tokens.next();
            match tokens.next() {
                None => { set.push((first, first)); set.push(('-', '-')); break; }
                Some((_, last)) => { if first <= last { set.push((first, last)); } }
            }
        } else { set.push((first, first)); }
    }
    NativeGlob::Class(negate, set)
}

fn native_glob_compile(pattern: &str) -> Vec<NativeGlob> {
    let p: Vec<char> = pattern.chars().collect();
    let n = p.len();
    let mut out = Vec::new();
    let mut i = 0;
    while i < n {
        let c = p[i];
        i += 1;
        if c == '*' {
            out.push(NativeGlob::Star);
            while i < n && p[i] == '*' { i += 1; }
        } else if c == '?' {
            out.push(NativeGlob::Any);
        } else if c == '[' {
            let mut j = i;
            if j < n && p[j] == '!' { j += 1; }
            if j < n && p[j] == ']' { j += 1; }
            while j < n && p[j] != ']' { j += 1; }
            if j >= n { out.push(NativeGlob::Char('[')); continue; }
            let mut stuff: Vec<(bool, char)> = Vec::new();
            if !p[i..j].contains(&'-') {
                stuff.extend(p[i..j].iter().map(|&c| (c == '\\', c)));
            } else {
                let mut chunks: Vec<Vec<char>> = Vec::new();
                let mut k = if p[i] == '!' { i + 2 } else { i + 1 };
                loop {
                    let found = if k < j { p[k..j].iter().position(|&c| c == '-').map(|offset| k + offset) } else { None };
                    let Some(dash) = found else { break };
                    chunks.push(p[i..dash].to_vec());
                    i = dash + 1;
                    k = dash + 3;
                }
                let chunk = p[i..j].to_vec();
                if !chunk.is_empty() { chunks.push(chunk); } else { chunks.last_mut().unwrap().push('-'); }
                let mut k = chunks.len() - 1;
                while k > 0 {
                    if chunks[k - 1].last() > chunks[k].first() {
                        let tail: Vec<char> = chunks[k][1..].to_vec();
                        chunks[k - 1].pop();
                        chunks[k - 1].extend(tail);
                        chunks.remove(k);
                    }
                    k -= 1;
                }
                for (index, chunk) in chunks.iter().enumerate() {
                    if index > 0 { stuff.push((false, '-')); }
                    stuff.extend(chunk.iter().map(|&c| (c == '\\' || c == '-', c)));
                }
            }
            i = j + 1;
            if stuff.is_empty() { out.push(NativeGlob::Never); continue; }
            if stuff.len() == 1 && stuff[0] == (false, '!') { out.push(NativeGlob::Any); continue; }
            for token in stuff.iter_mut() { if !token.0 && matches!(token.1, '&' | '~' | '|') { token.0 = true; } }
            if stuff[0] == (false, '!') { stuff[0] = (false, '^'); }
            else if stuff[0] == (false, '^') || stuff[0] == (false, '[') { stuff[0].0 = true; }
            out.push(native_glob_class(stuff));
        } else {
            out.push(NativeGlob::Char(c));
        }
    }
    out
}

fn native_glob_step(token: &NativeGlob, c: char) -> bool {
    match token {
        NativeGlob::Any => true,
        NativeGlob::Never | NativeGlob::Star => false,
        NativeGlob::Char(expected) => *expected == c,
        NativeGlob::Class(negate, set) => set.iter().any(|&(lo, hi)| lo <= c && c <= hi) != *negate,
    }
}

fn native_fnmatch(name: &str, pattern: &str) -> bool {
    let tokens = native_glob_compile(pattern);
    let text: Vec<char> = name.chars().collect();
    let (mut t, mut s) = (0usize, 0usize);
    let mut resume: Option<(usize, usize)> = None;
    loop {
        if t < tokens.len() {
            if let NativeGlob::Star = tokens[t] { resume = Some((t, s)); t += 1; continue; }
            if s < text.len() && native_glob_step(&tokens[t], text[s]) { t += 1; s += 1; continue; }
        } else if s == text.len() {
            return true;
        }
        match resume {
            Some((star, start)) if start < text.len() => { resume = Some((star, start + 1)); t = star + 1; s = start + 1; }
            _ => return false,
        }
    }
}
'''
