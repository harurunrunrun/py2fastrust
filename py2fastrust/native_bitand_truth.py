"""Truth and bit count of ``x & y`` for arbitrary-precision ints without building it.

``if mask & bit:`` is the usual bitset membership test. With arbitrary
precision the conjunction allocates a new integer only for its zero test.
When both operands are proved ints, the test reads the operands' words in
place. Both operands are evaluated in source order exactly as for the
materialized expression; ``int & int`` raises nothing. ``(x & y).bit_count()``
counts the common bits the same way.
"""
import ast


def emit_class(emitter, node):
    from .native_classes import Expression, domain
    if emitter.model.integer != 'bigint':return None
    if not (isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitAnd)):return None
    if any(domain(emitter.kind(part)) != 'int' for part in (node.left, node.right, node)):return None
    from .native_integer_windows import frame
    window = frame(emitter, node)
    if window is not None:
        return Expression(f'!({window.code}).is_zero()', 'bool')
    setup, first, second = _operands(emitter, node)
    return Expression('{' + setup + first + '.bitand_truth(&' + second + ')}', 'bool')


def _operands(emitter, operand):
    left_setup, left = emitter.capture(emitter.expression(operand.left))
    right_setup, right = emitter.capture(emitter.expression(operand.right))
    left, right = emitter.scalar(left), emitter.scalar(right)
    first, second = emitter.fresh(), emitter.fresh()
    setup = (left_setup + 'let ' + first + ':NativeInt=' + left.code + ';' + right_setup +
             'let ' + second + ':NativeInt=' + right.code + ';')
    return setup, first, second


def emit_class_count(emitter, node):
    from .native_classes import Expression, domain
    if emitter.model.integer != 'bigint':return None
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'bit_count'
            and not node.args and not node.keywords):return None
    operand = node.func.value
    if not (isinstance(operand, ast.BinOp) and isinstance(operand.op, ast.BitAnd)):return None
    if any(domain(emitter.kind(part)) != 'int' for part in (operand.left, operand.right, operand, node)):return None
    setup, first, second = _operands(emitter, operand)
    code = '{' + setup + 'class_from_usize(' + first + '.bitand_count(&' + second + '))}'
    return Expression(code, emitter.kind(node))
