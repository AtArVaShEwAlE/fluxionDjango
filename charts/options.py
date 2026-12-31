"""Whitelist cleaner for chart_options (customisation panel).

Anything not on the whitelist, or with a bad value, is dropped silently.
Never raises. Output only holds keys the user actually set.
"""
import math
import re

HEX_COLOR = re.compile(r'^#[0-9a-fA-F]{6}$')
LEGEND_POSITIONS = ('top', 'bottom', 'left', 'right')
MAX_TITLE = 120
MAX_AXIS_TITLE = 60
MIN_FONT = 10
MAX_FONT = 24
MAX_COLORS = 10
REF_LINES = ('avg', 'min', 'max')
SORTS = ('asc', 'desc')
NUMBER_FORMATS = ('plain', 'percent', 'usd', 'eur', 'inr', 'gbp')
MIN_TOP_N = 3
MAX_TOP_N = 20
MIN_LAST_N = 3
MAX_LAST_N = 200
MAX_ROW = 10_000_000

ENTRANCES = ('grow', 'rise', 'fade', 'draw')
POINT_STYLES = ('circle', 'rect', 'triangle', 'none')
MIN_RADIUS = 0
MAX_RADIUS = 20
MIN_LINE = 1
MAX_LINE = 6
LINE_STYLES = ('dashed', 'dotted', 'stepped')
GRID_STYLES = ('dashed', 'dotted')

def _text(value, limit):
    """Stripped string, or None if not a string / empty / too long."""
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value or len(value) > limit:
        return None
    return value


def _font_size(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, int) and MIN_FONT <= value <= MAX_FONT:
        return value
    return None


def _colors(value):
    """List of #RRGGBB. One bad entry drops the whole list (positions matter)."""
    if not isinstance(value, list) or not value:
        return None
    value = value[:MAX_COLORS]
    if not all(isinstance(c, str) and HEX_COLOR.match(c) for c in value):
        return None
    return value


def _legend(value):
    if not isinstance(value, dict):
        return None
    out = {}
    if isinstance(value.get('show'), bool):
        out['show'] = value['show']
    position = value.get('position')
    if isinstance(position, str) and position in LEGEND_POSITIONS:
        out['position'] = position
    return out or None


def _background(value):
    """'light', 'dark' or #RRGGBB."""
    if isinstance(value, str) and (value in ('light', 'dark') or HEX_COLOR.match(value)):
        return value
    return None


def clean_options(raw):
    if not isinstance(raw, dict):
        return {}
    out = {}
    for key in ('show_title', 'grid', 'smooth', 'value_labels', 'highlight', 'trendline',
                'log_scale', 'gradient', 'animate', 'second_axis', 'center_total', 'insight', 'zoom',
                'spark_points', 'spark_minmax', 'spark_header', 'shadow'):
        if isinstance(raw.get(key), bool):
            out[key] = raw[key]
    for key, limit in (('title_text', MAX_TITLE), ('x_title', MAX_AXIS_TITLE),
                       ('y_title', MAX_AXIS_TITLE)):
        text = _text(raw.get(key), limit)
        if text is not None:
            out[key] = text
    legend = _legend(raw.get('legend'))
    if legend:
        out['legend'] = legend
    size = _font_size(raw.get('font_size'))
    if size is not None:
        out['font_size'] = size
    refs = raw.get('ref_lines')
    if (isinstance(refs, list) and 0 < len(refs) <= 3
            and all(isinstance(r, str) and r in REF_LINES for r in refs)):
        out['ref_lines'] = [r for r in REF_LINES if r in refs]
    for key, allowed in (('sort', SORTS), ('number_format', NUMBER_FORMATS),
                         ('entrance', ENTRANCES), ('point_style', POINT_STYLES),
                         ('line_style', LINE_STYLES), ('grid_style', GRID_STYLES)):
        value = raw.get(key)
        if isinstance(value, str) and value in allowed:
            out[key] = value
    if raw.get('unusual') is True:
        out['unusual'] = True
    goal = raw.get('goal')
    if type(goal) in (int, float) and -1e15 < goal < 1e15:
        out['goal'] = goal
    change = raw.get('what_if')
    if type(change) is int and change and -50 <= change <= 50:
        out['what_if'] = change
    ahead = raw.get('forecast')
    if type(ahead) is int and ahead in (3, 6, 12):
        out['forecast'] = ahead
    top = raw.get('top_n')
    if isinstance(top, float) and top.is_integer():
        top = int(top)
    if isinstance(top, int) and not isinstance(top, bool) and MIN_TOP_N <= top <= MAX_TOP_N:
        out['top_n'] = top
    last = raw.get('last_n')
    if isinstance(last, float) and last.is_integer():
        last = int(last)
    if isinstance(last, int) and not isinstance(last, bool) and MIN_LAST_N <= last <= MAX_LAST_N:
        out['last_n'] = last
    for key in ('row_from', 'row_to'):   # Customise: Rows from / to (1-based row numbers)
        value = raw.get(key)
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        if isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= MAX_ROW:
            out[key] = value
    if 'row_from' in out and 'row_to' in out and out['row_to'] < out['row_from']:
        del out['row_to']
    for key in ('x_min', 'x_max'):   # density: value range
        value = raw.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and abs(value) <= 1e15:
            out[key] = float(value)
    for key, lo, hi in (('bar_radius', MIN_RADIUS, MAX_RADIUS), ('line_width', MIN_LINE, MAX_LINE),
                        ('bar_width', 10, 100), ('bar_gap', 0, 80), ('hole_size', 0, 85),
                        ('slice_gap', 0, 20), ('area_opacity', 5, 100)):
        value = raw.get(key)
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        if isinstance(value, int) and not isinstance(value, bool) and lo <= value <= hi:
            out[key] = value
    background = _background(raw.get('background'))
    if background:
        out['background'] = background
    target = raw.get('target')
    if (isinstance(target, (int, float)) and not isinstance(target, bool)
            and abs(target) <= 1e15 and math.isfinite(target)):
        out['target'] = float(target)
    for key in ('color_above', 'color_below'):
        value = raw.get(key)
        if isinstance(value, str) and HEX_COLOR.match(value):
            out[key] = value
    colors = _colors(raw.get('series_colors'))
    if colors:
        out['series_colors'] = colors
    return out