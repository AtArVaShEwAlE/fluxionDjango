"""Plain sentences about how values change over time. No Django imports."""


def _num(value):
    return f'{value:,.0f}' if abs(value) >= 100 else f'{value:,.2f}'.rstrip('0').rstrip('.')


def describe(name, series):
    """series: pandas Series indexed by period label, oldest first."""
    s = series.dropna()
    if len(s) < 4:
        return [f'{name}: too little data for a trend.']
    part = max(1, min(3, len(s) // 4))
    start, end = s.iloc[:part].mean(), s.iloc[-part:].mean()
    if start:
        change = (end - start) / abs(start) * 100
        move = 'stayed about the same' if abs(change) < 3 else f"went {'up' if change > 0 else 'down'} {abs(change):.0f}%"
    else:
        move = f'moved from {_num(start)} to {_num(end)}'
    return [f'{name} {move} (start of the data compared with the end).',
            f'Highest: {_num(s.max())} in {s.idxmax()}. Lowest: {_num(s.min())} in {s.idxmin()}.',
            f'Latest: {_num(s.iloc[-1])} in {s.index[-1]}, before that {_num(s.iloc[-2])}.']


def relations(table):
    """How pairs of columns move. Compares period-to-period changes, so shared growth is not enough."""
    lines, names = [], list(table.columns)
    for i, first in enumerate(names):
        for second in names[i + 1:]:
            pair = table[[first, second]].dropna().diff().dropna()
            if len(pair) < 6 or (pair.std() == 0).any():
                continue
            r = pair[first].corr(pair[second])
            how = 'usually move together' if r > 0.5 else 'usually move in opposite directions' if r < -0.5 else 'show no clear link'
            lines.append(f'{first} and {second} {how}.')
    if lines:
        lines.append('A link does not prove that one causes the other.')
    return lines


def facts(name, series):
    """The same story as describe(), as numbers for the cards. None if there is too little data."""
    s = series.dropna()
    if len(s) < 4:
        return None
    part = max(1, min(3, len(s) // 4))
    start, end = float(s.iloc[:part].mean()), float(s.iloc[-part:].mean())
    point = lambda i: {'at': str(s.index[i]), 'value': float(s.iloc[i])}
    return {'name': str(name), 'start': start, 'end': end,
            'percent': (end - start) / abs(start) * 100 if start else None,
            'high': {'at': str(s.idxmax()), 'value': float(s.max())},
            'low': {'at': str(s.idxmin()), 'value': float(s.min())},
            'latest': point(-1), 'previous': point(-2),
            'points': [float(v) for v in s.iloc[-60:]], 'labels': [str(i) for i in s.index[-60:]]}
