# Contributing

Thank you for your interest in py2fastrust.

## Pull requests

Pull requests are not accepted. Any pull request will be closed without review.
Please open an issue instead.

## Issues

Only the following two kinds of issues are accepted.

### Programs that cannot be transpiled

Open an issue when a valid Python 3.14 program is rejected, for example with an
`E006` diagnostic, or when the transpiler itself fails while processing it.

### Bugs

Open an issue when a transpiled program does not behave as expected, for example:

- the compiled program's output, exit status or raised exception differs from CPython,
- the generated Rust source fails to compile or produces compiler warnings,
- the transpiler crashes or produces an incorrect diagnostic.

In `i64` and `i128` modes, integer results wrap to the selected width by design
(see [README.md](README.md)). A difference that `--int bigint` resolves is not a bug.

### What to include

- A minimal Python program that reproduces the problem.
- The standard input used, if any.
- The command or `TranspileOptions` used, including the integer and string modes.
- The full diagnostic, compiler error or the expected and actual output.
- The versions of Python, Rust and py2fastrust.

Only submit code that you are allowed to share.

Other issues, such as feature requests and general questions, may be closed.
