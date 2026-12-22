"""Calculated fields. The browser sends a tree (JSON), never formula text. No eval."""
import pandas as pd

MAX_FIELDS = 5
MAX_DEPTH = 3
MAX_NAME = 40
MAX_TEXT = 200

# op -> number of args
OPS = {
    'add': 2, 'sub': 2, 'mul': 2, 'div': 2, 'round': 2, 'abs': 1,
    'if': 4,   # left, right, then, else  (+ "cmp")
    'upper': 1, 'lower': 1, 'length': 1, 'left': 2, 'concat': 2,
    'year': 1, 'month': 1, 'day': 1, 'weekday': 1,
}
COMPARE = {'eq': 'eq', 'ne': 'ne', 'gt': 'gt', 'ge': 'ge', 'lt': 'lt', 'le': 'le'}


def apply_calc_fields(df, fields):
    """Return a copy of df with one new column per field. Raises ValueError."""
    if not fields:
        return df
    if not isinstance(fields, list) or len(fields) > MAX_FIELDS:
        raise ValueError(f'Use a maximum of {MAX_FIELDS} calculated fields')
    out = df.copy()
    for field in fields:
        if not isinstance(field, dict):
            raise ValueError('A calculated field is not correct')
        name = str(field.get('name') or '').strip()
        if not name or len(name) > MAX_NAME:
            raise ValueError(f'A field name must have 1 to {MAX_NAME} characters')
        if name.lower() in {str(c).lower() for c in out.columns}:
            raise ValueError(f'The name "{name}" is already a column')
        out[name] = _eval(out, field, 1)
    return out


def _eval(df, node, depth):
    if not isinstance(node, dict):
        raise ValueError('A calculated field is not correct')
    if 'col' in node:
        col = node['col']
        if not isinstance(col, str) or col not in df.columns:
            raise ValueError(f'Column "{col}" was not found')
        return df[col]
    if 'num' in node:
        try:
            value = float(node['num'])
        except (TypeError, ValueError):
            raise ValueError('A number is not correct')
        return pd.Series(value, index=df.index)
    if 'text' in node:
        return pd.Series(str(node['text'])[:MAX_TEXT], index=df.index)

    op, args = node.get('op'), node.get('args')
    if not isinstance(op, str) or op not in OPS:
        raise ValueError('This operation is not available')
    if not isinstance(args, list) or len(args) != OPS[op]:
        raise ValueError(f'"{op}" needs {OPS[op]} values')
    if depth > MAX_DEPTH:
        raise ValueError('The formula has too many levels')
    values = [_eval(df, a, depth + 1) for a in args]

    if op == 'if':
        return _if(values, node.get('cmp'))
    if op in ('upper', 'lower', 'length', 'left', 'concat'):
        return _text_op(op, values, args)
    if op in ('year', 'month', 'day', 'weekday'):
        return _date_op(op, values[0])

    a = _number(values[0])
    if op == 'abs':
        return a.abs()
    if op == 'round':
        node_places = args[1].get('num') if isinstance(args[1], dict) else None
        try:
            places = int(node_places)
        except (TypeError, ValueError):
            raise ValueError('"round" needs a whole number of decimals')
        return a.round(max(0, min(places, 6)))
    b = _number(values[1])
    if op == 'add':
        return a + b
    if op == 'sub':
        return a - b
    if op == 'mul':
        return a * b
    return a / b.where(b != 0)   # divide by 0 -> empty


def _number(s):
    if pd.api.types.is_numeric_dtype(s):
        return s.astype('float64')
    nums = pd.to_numeric(s, errors='coerce')
    if (nums.isna() & s.notna()).any():
        raise ValueError('A math operation needs number columns')
    return nums.astype('float64')


def _text(s):
    return s.astype('string')


def _text_op(op, values, args):
    a = _text(values[0])
    if op == 'upper':
        return a.str.upper().astype(object)
    if op == 'lower':
        return a.str.lower().astype(object)
    if op == 'length':
        return a.str.len().astype('float64')
    if op == 'left':
        try:
            n = int(args[1].get('num'))
        except (TypeError, ValueError, AttributeError):
            raise ValueError('"left" needs a number of characters')
        return a.str.slice(0, max(0, min(n, MAX_TEXT))).astype(object)
    return (a + _text(values[1])).str.slice(0, MAX_TEXT).astype(object)


def _date_op(op, s):
    if pd.api.types.is_numeric_dtype(s):
        raise ValueError('A date operation needs a date column')
    d = pd.to_datetime(s, errors='coerce', format='mixed')
    if d.notna().sum() == 0:
        raise ValueError('A date operation needs a date column')
    if op == 'weekday':
        return d.dt.day_name()
    return getattr(d.dt, op).astype('float64')


def _if(values, cmp):
    if not isinstance(cmp, str) or cmp not in COMPARE:
        raise ValueError('"if" needs a comparison')
    left, right, then, other = values
    if pd.api.types.is_numeric_dtype(left) or pd.api.types.is_numeric_dtype(right):
        left, right = _number(left), _number(right)
    else:
        left, right = _text(left).fillna(''), _text(right).fillna('')
    test = getattr(left, COMPARE[cmp])(right).fillna(False).astype(bool)
    if pd.api.types.is_numeric_dtype(then) != pd.api.types.is_numeric_dtype(other):
        then, other = then.astype(object), other.astype(object)
    return then.where(test, other)