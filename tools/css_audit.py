"""Read-only audit for UI step 8 (cleanup). Changes nothing.
Run from the project root:  python tools\\css_audit.py
Prints a short summary and writes the full list to css_audit.txt (delete that file after).
Dead = a rule where a class or id in every selector is not found anywhere in templates, JS or Python.
JS that builds class names from pieces can give false hits, so this only FLAGS. A person checks each one."""
import re
from pathlib import Path

ROOT = Path('.')
SKIP = ('venv', '.venv', 'node_modules', 'staticfiles', 'migrations', '.git')


def ok(p):
    return not any(x in p.parts for x in SKIP)


def read(p):
    return p.read_text(encoding='utf-8', errors='ignore')


css_files = sorted((ROOT / 'static' / 'css').glob('*.css'))
js_files = sorted((ROOT / 'static' / 'js').glob('*.js'))
tpl_files = [p for p in ROOT.rglob('*.html') if ok(p)]
py_files = [p for p in ROOT.rglob('*.py') if ok(p) and p.name not in ('css_prune.py', 'css_audit.py', 'ui_fonts.py')]

tpl_text = '\n'.join(read(p) for p in tpl_files)
js_text = '\n'.join(read(p) for p in js_files)
py_text = '\n'.join(read(p) for p in py_files)
css_text = {p.name: read(p) for p in css_files}
corpus = tpl_text + '\n' + js_text + '\n' + py_text


# ---------- 1. files nobody links ----------
def refs(name, own):
    others = '\n'.join(t for n, t in css_text.items() if n != own)
    return sum(src.count(name) for src in (tpl_text, js_text, py_text, others))


unlinked = [p.name for p in css_files if refs(p.name, p.name) == 0]
unlinked_js = [p.name for p in js_files if refs(p.name, p.name) == 0]
empty = [p.name for p in css_files if p.stat().st_size == 0]


# ---------- 2. dead rules ----------
def rule_preludes(text):
    text = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
    out, buf, depth, skip, stack = [], '', 0, None, []
    for ch in text:
        if ch == '{':
            prelude = buf.strip()
            buf = ''
            depth += 1
            if skip is not None:
                stack.append('skip')
                continue
            if prelude.startswith('@'):
                if re.match(r'@(-webkit-)?(keyframes|font-face|page)', prelude):
                    skip = depth
                    stack.append('skip')
                else:
                    stack.append('at')
            else:
                out.append(prelude)
                stack.append('rule')
                skip = depth
        elif ch == '}':
            depth -= 1
            buf = ''
            if stack:
                stack.pop()
            if skip is not None and depth < skip:
                skip = None
        elif ch == ';' and skip is None:
            buf = ''
        elif skip is None:
            buf += ch
    return out


TOKEN = re.compile(r'(?<![\w-])[.#]([A-Za-z_][\w-]*)')
cache = {}


def present(name):
    if name not in cache:
        cache[name] = name in corpus
    return cache[name]


def selector_dead(sel):
    sel = re.sub(r'\[[^\]]*\]', '', sel)
    names = TOKEN.findall(sel)
    return bool(names) and any(not present(n) for n in names)


report, stats = [], []
for name, text in css_text.items():
    total = dead = 0
    for prelude in rule_preludes(text):
        total += 1
        parts = [s for s in prelude.split(',') if s.strip()]
        if parts and all(selector_dead(s) for s in parts):
            dead += 1
            report.append('%s :: %s' % (name, re.sub(r'\s+', ' ', prelude)[:150]))
    stats.append((dead, total, name))

# ---------- 3. fonts ----------
GENERIC = {'inter', 'sans-serif', 'serif', 'monospace', 'system-ui', 'inherit', 'initial', '-apple-system',
           'blinkmacsystemfont', 'segoe ui', 'roboto', 'helvetica', 'arial', 'ui-monospace', 'consolas',
           'menlo', 'monaco', 'courier new', 'cursive', 'emoji', 'ui-sans-serif', 'helvetica neue', 'sfmono-regular',
           'sf mono', 'liberation mono', 'noto sans', 'apple color emoji', 'segoe ui emoji', 'oxygen', 'ubuntu', 'cantarell',
           'fira sans', 'droid sans', 'var(--pa-font-body)', 'var(--pa-font-display)', 'var(--ln-font-body)', 'var(--ln-font-display)'}
fonts = {}
for p in css_files + [q for q in tpl_files]:
    t = read(p)
    names = set()
    for m in re.finditer(r'font-family\s*[:=]\s*["\']?([^;}"]+)', t):
        for f in m.group(1).split(','):
            f = f.strip().rstrip(')').strip().strip('\'"').strip()
            if f and f.lower() not in GENERIC and not f.lower().startswith('var('):
                names.add(f)
    for m in re.finditer(r'fonts\.googleapis\.com/css2?\?family=([^"\'&]+)', t):
        for f in m.group(1).split('|'):
            f = f.split(':')[0].replace('+', ' ')
            if f.lower() != 'inter':
                names.add('[link] ' + f)
    if names:
        fonts[p.name] = sorted(names)

# ---------- output ----------
lines = []
lines.append('FILES NOBODY LINKS (css): ' + (', '.join(unlinked) or 'none'))
lines.append('FILES NOBODY LINKS (js):  ' + (', '.join(unlinked_js) or 'none'))
lines.append('EMPTY CSS FILES:          ' + (', '.join(empty) or 'none'))
lines.append('')
lines.append('DEAD RULES PER FILE (dead / total), worst first')
for dead, total, name in sorted(stats, reverse=True):
    if dead:
        lines.append('  %-26s %4d / %d' % (name, dead, total))
lines.append('  TOTAL dead: %d of %d rules' % (sum(s[0] for s in stats), sum(s[1] for s in stats)))
lines.append('')
lines.append('OTHER FONTS (not Inter)')
for f, n in sorted(fonts.items()):
    lines.append('  %-26s %s' % (f, ' | '.join(n)))
print('\n'.join(lines))
Path('css_audit.txt').write_text('\n'.join(lines) + '\n\nDEAD RULES, FULL LIST\n' + '\n'.join(report) + '\n', encoding='utf-8')
print('\nFull list written to css_audit.txt (delete it when done).')
