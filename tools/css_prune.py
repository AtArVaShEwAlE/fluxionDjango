"""UI step 8 (H2): remove dead CSS rules. Run from the project root:  python tools\\css_prune.py
Only touches rules where EVERY selector uses a class from DEAD below, and where that class is found
nowhere in templates, JS or Python right now. Everything else stays. Git is the backup: commit first.
Add --dry to only print what would go."""
import re
import sys
from pathlib import Path

DEAD = set('''
action-button action-content action-icon actions-list
user-btn user-dropdown user-avatar user-name dropdown-item
report-card-body report-card-footer report-icon report-actions
chart-card-body chart-card-footer
live-section-title live-step live-actions live-head lb-card
bd-panel bd-panel-title st-btn-ghost
ab-eyebrow ab-dot ct-eyebrow ct-dot fq-eyebrow
gr-grid gr-group gr-group-name gr-group-desc gr-group-meta gr-chart-actions gr-center gl-head gd-tab-danger
lx-ping
container-sm footer-container grid-2 grid-3 grid-4
mb-0 mb-1 mb-2 mb-3 mb-4 mt-0 mt-1 mt-2 mt-3 mt-4 text-center text-primary
'''.split())

DRY = '--dry' in sys.argv
SKIP = ('venv', '.venv', 'node_modules', 'staticfiles', 'migrations', '.git')


def ok(p):
    return not any(x in p.parts for x in SKIP)


def rd(p):
    return p.read_text(encoding='utf-8', errors='ignore')


root = Path('.')
TOOLS = ('css_prune.py', 'css_audit.py', 'ui_fonts.py')   # these files list class names, so they do not count as code
corpus = '\n'.join(rd(p) for ext in ('*.html', '*.py') for p in root.rglob(ext) if ok(p) and p.name not in TOOLS)
corpus += '\n' + '\n'.join(rd(p) for p in (root / 'static' / 'js').glob('*.js'))
still_used = {c for c in DEAD if c in corpus}
if still_used:
    print('SKIPPED (class now found in code): ' + ', '.join(sorted(still_used)))
LIVE_DEAD = DEAD - still_used
TOKEN = re.compile(r'(?<![\w-])\.([A-Za-z_][\w-]*)')


def find_rules(t):
    n, i, stack, out, bs, skip = len(t), 0, [], [], 0, None
    while i < n:
        c = t[i]
        if c == '/' and t[i:i + 2] == '/*':
            j = t.find('*/', i + 2)
            j = n if j < 0 else j + 2
            if skip is None:
                bs = j
            i = j
            continue
        if c in '"\'':
            j = i + 1
            while j < n and t[j] != c:
                j += 2 if t[j] == '\\' else 1
            i = j + 1
            continue
        if c == '{':
            pre = t[bs:i].strip()
            if skip is not None:
                stack.append(None)
            elif pre.startswith('@'):
                kind = 'skip' if re.match(r'@(-webkit-)?(keyframes|font-face|page)', pre) else 'at'
                stack.append({'kind': kind, 'start': bs, 'pre': pre, 'open': i})
                if kind == 'skip':
                    skip = len(stack)
            else:
                stack.append({'kind': 'rule', 'start': bs, 'pre': pre, 'open': i})
                skip = len(stack)
            i += 1
            bs = i
            continue
        if c == '}':
            if stack:
                item = stack.pop()
                if item and item['kind'] in ('rule', 'at'):
                    item['end'] = i + 1
                    out.append(item)
                if skip is not None and len(stack) < skip:
                    skip = None
            i += 1
            bs = i
            continue
        if c == ';' and skip is None:
            bs = i + 1
        i += 1
    return out


def is_dead(pre):
    parts = [s for s in pre.split(',') if s.strip()]
    if not parts:
        return False
    for s in parts:
        s = re.sub(r'\[[^\]]*\]', '', s)
        if not (set(TOKEN.findall(s)) & LIVE_DEAD):
            return False
    return True


def cut(t, spans):
    for a, b in sorted(spans, reverse=True):
        while a < b and t[a] in ' \t\r\n':        # the span starts right after the previous rule: skip its blank lines
            a += 1
        while a > 0 and t[a - 1] in ' \t':
            a -= 1
        while b < len(t) and t[b] in '\r\n':
            b += 1
            if t[b - 1] == '\n':
                break
        t = t[:a] + t[b:]
    return t


total = 0
for p in sorted((root / 'static' / 'css').glob('*.css')):
    raw = p.read_bytes().decode('utf-8', errors='ignore')
    t = raw
    removed = []
    spans = [(r['start'], r['end']) for r in find_rules(t) if r['kind'] == 'rule' and is_dead(r['pre'])]
    removed += [re.sub(r'\s+', ' ', t[a:b].split('{')[0]).strip()[:90] for a, b in spans]
    t = cut(t, spans)
    while True:                       # drop @media blocks that are now empty
        empty = [(r['start'], r['end']) for r in find_rules(t)
                 if r['kind'] == 'at' and not re.sub(r'/\*.*?\*/|\s', '', t[r['open'] + 1:r['end'] - 1], flags=re.S)]
        if not empty:
            break
        t = cut(t, empty)
    nl = '\r\n' if '\r\n' in raw else '\n'
    t = re.sub(r'(?:\r?\n){4,}', nl * 3, t)
    t = re.sub(r'(\r?\n)(?:[ \t]*\r?\n)+([ \t]*\})', r'\1\2', t)
    if removed:
        total += len(removed)
        print('%-26s -%d rules' % (p.name, len(removed)))
        for r in removed:
            print('      ' + r)
        if not DRY:
            p.write_bytes(t.encode('utf-8'))
print('\nTOTAL removed: %d%s' % (total, '  (dry run, nothing written)' if DRY else ''))
