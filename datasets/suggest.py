"""Chart suggestions from the data itself, not only from column names.
Each candidate gets a score from 0 to 100 and a short reason."""
import re
import warnings

import numpy as np
import pandas as pd

SAMPLE = 5000
ID_NAME = re.compile(r'(^|[_\s])(id|no|code|zip|pin|phone|index|serial)($|[_\s.])|Id$|ID$', re.I)
# A sum of these has no meaning (sum of prices, sum of temperatures)
NOT_ADDITIVE = re.compile(r'price|rate|percent|%|temp|score|rating|avg|average|mean|age\b|ratio|humidity|aqi|margin|year', re.I)


def profile(df):
    """Give each column one role: date, number, category or ignore."""
    dates, nums, cats = {}, {}, {}
    for col in df.columns:
        s = df[col].dropna()
        if s.empty or s.nunique() < 2:
            continue
        unique = s.nunique()
        if pd.api.types.is_datetime64_any_dtype(s):
            dates[col] = df[col]
        elif pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s):
            whole = bool((s % 1 == 0).all())
            if str(col).strip().lower() == 'year' and s.between(1900, 2100).all():
                dates[col] = df[col]
            elif not (ID_NAME.search(str(col)) and whole):
                nums[col] = df[col].astype(float)
        else:
            text = s.astype(str)
            if text.head(200).str.match(r'^\s*(\d{4}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|[A-Za-z]{3,9}[ -]\d{2,4})').mean() > 0.9:
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore')
                    parsed = pd.to_datetime(df[col], errors='coerce', format='mixed')
                if parsed.notna().sum() >= 0.9 * len(s):
                    dates[col] = parsed
                    continue
            if 2 <= unique <= 40:
                cats[col] = df[col].astype(str).where(df[col].notna())
    return dates, nums, cats


def eta_squared(groups, values):
    """Part (0 to 1) of the variation in a number that the groups explain."""
    d = pd.DataFrame({'g': groups, 'v': values}).dropna()
    k, n = d.g.nunique(), len(d)
    if k < 2 or n <= k:
        return 0.0
    mean = d.v.mean()
    total = ((d.v - mean) ** 2).sum()
    if not total:
        return 0.0
    g = d.groupby('g').v.agg(['mean', 'count'])
    raw = (g['count'] * (g['mean'] - mean) ** 2).sum() / total
    # Adjust for chance: many small groups explain some variation by luck
    return float(max(0.0, 1 - (1 - raw) * (n - 1) / (n - k)))


def trend_strength(dates, values):
    """(R squared of a straight line over the dates, direction, number of dates)."""
    d = pd.DataFrame({'d': dates, 'v': values}).dropna()
    t = d.groupby('d').v.sum().sort_index()
    if len(t) > 60:
        t = t.groupby(np.arange(len(t)) * 30 // len(t)).mean()
    if len(t) < 3 or t.std() == 0:
        return 0.0, 'flat', len(t)
    r = np.corrcoef(np.arange(len(t)), t.values)[0, 1]
    return float(r * r), 'up' if r > 0 else 'down', len(t)


def correlations(nums):
    """Pairs of numbers, strongest first. Uses Pearson (line) and Spearman (curve)."""
    if len(nums) < 2:
        return []
    frame = pd.DataFrame(nums).iloc[:, :12]
    pearson = frame.corr(min_periods=8)
    spearman = frame.rank().corr(min_periods=8)
    pairs = []
    cols = list(frame.columns)
    for i, a in enumerate(cols):
        for b in cols[i + 1:]:
            p, s = pearson.loc[a, b], spearman.loc[a, b]
            if pd.notna(p) and pd.notna(s):
                pairs.append((max(abs(p), abs(s)), a, b, p if abs(p) >= abs(s) else s))
    return sorted(pairs, key=lambda x: -x[0])


def suggest(df, limit=8):
    if len(df) > SAMPLE:
        df = df.sample(SAMPLE, random_state=1).sort_index()
    dates, nums, cats = profile(df)
    found = {}

    def add(kind, score, x, ys, why):
        score = int(round(min(score, 99)))
        if kind not in found or score > found[kind]['score']:
            found[kind] = {'type': kind, 'score': score, 'x': x, 'ys': ys, 'why': why}

    # Numbers that change the most come first
    ranked = sorted(nums, key=lambda c: (bool(NOT_ADDITIVE.search(str(c))),
                                         -min(nums[c].std() / (abs(nums[c].mean()) or 1), 10)))
    addable = [c for c in ranked if not NOT_ADDITIVE.search(str(c))]

    for date, when in dates.items():
        once = when.dropna().is_unique
        for n in ranked[:4]:
            if n not in addable and not once:
                continue  # the chart adds rows together, which is wrong here
            r2, way, points = trend_strength(when, nums[n])
            if points < 3:
                continue
            why = (f'{n} goes {way} over {date}' if r2 >= 0.3 else f'{n} changes over {date}')
            add('line', 70 + 25 * r2 + min(points, 20) / 5 + (5 if n in addable else 0), date, [n], why)
            add('area', 60 + 20 * r2 + (5 if n in addable else 0), date, [n], why)
        if len(addable) > 1:
            add('dual_line', 66, date, addable[:2], f'Compare {addable[0]} and {addable[1]} over {date}')

    for cat, groups in list(cats.items())[:8]:
        k = groups.nunique()
        once = groups.dropna().is_unique
        for n in ranked[:4]:
            effect = eta_squared(groups, nums[n])
            if effect >= 0.1 and not once:
                add('boxplot', 52 + 45 * effect, cat, [n], f'{cat} changes {n} a lot')
            if n not in addable and not once:
                continue
            totals = nums[n].groupby(groups).sum()
            total = totals.sum()
            if total == 0:
                continue
            spread = totals.std() / (abs(totals.mean()) or 1)
            base = 55 + 20 * min(spread, 1) + 10 * effect
            add('bar', base + (8 if k <= 15 else -5), cat, [n], f'{n} by {cat} ({k} groups)')
            if (totals >= 0).all():
                top = totals.max() / total
                if k <= 6:
                    add('pie', base + 25 * top - 6, cat, [n], f'Largest {cat} has {top:.0%} of {n}')
                    add('doughnut', base + 25 * top - 9, cat, [n], f'Share of {n} by {cat}')
                lead = totals.sort_values(ascending=False).head(max(1, round(k * 0.2))).sum() / total
                if k >= 7 and lead >= 0.4:
                    add('pareto', 60 + 40 * lead, cat, [n], f'Top 20% of {cat} give {lead:.0%} of {n}')
            elif k <= 25:
                add('waterfall', base + 10, cat, [n], f'{n} has gains and losses by {cat}')
        if len(addable) > 1 and k <= 20:
            add('stacked', 58, cat, addable[:2], f'{addable[0]} and {addable[1]} by {cat}')

    for strength, a, b, r in correlations(nums)[:3]:
        if strength >= 0.3:
            word = 'strong' if strength >= 0.7 else 'some'
            how = 'rise together' if r > 0 else 'move opposite'
            add('scatter', 45 + 50 * strength, a, [b], f'{word.title()} link: {a} and {b} {how} (r = {r:.2f})')
    trio = ranked[:3]
    if len(trio) == 3 and len(df) <= 300:
        add('bubble', 48, trio[0], trio[1:], f'Size = {trio[2]}')

    for n in ranked[:3]:
        s = nums[n].dropna()
        if len(s) < 20 or s.nunique() < 8:
            continue
        skew = abs(float(s.skew()))
        q1, q3 = s.quantile([0.25, 0.75])
        odd = int(((s < q1 - 1.5 * (q3 - q1)) | (s > q3 + 1.5 * (q3 - q1))).sum())
        note = f', {odd} unusual values' if odd else ''
        add('histogram', 50 + 10 * min(skew, 3) + (8 if odd else 0), n, [], f'How {n} is spread{note}')

    if not found and cats:
        first = next(iter(cats))
        add('table', 40, first, [], 'Data is mostly text')

    return sorted(found.values(), key=lambda i: -i['score'])[:limit]
