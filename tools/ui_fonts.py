"""UI step 8 (H3): one font, Inter. Run from the project root:  python tools\\ui_fonts.py
Changes Bricolage Grotesque, Instrument Sans, DM Sans and Poppins to Inter in static/css/*.css and templates/**/*.html,
including the Google Fonts links. Prints every changed line. Git is the backup: commit first.
Add --dry to only print."""
import re
import sys
from pathlib import Path

DRY = '--dry' in sys.argv
OLD = r'Bricolage Grotesque|Instrument Sans|DM Sans|Poppins'
INTER_URL = 'family=Inter:wght@400;500;600;700;800'
root = Path('.')
files = sorted((root / 'static' / 'css').glob('*.css')) + sorted(p for p in (root / 'templates').rglob('*.html'))

changed_total = 0
for p in files:
    raw = p.read_bytes().decode('utf-8', errors='ignore')
    t = raw
    # Google Fonts links: Bricolage+Grotesque:wght@... -> Inter
    t = re.sub(r'family=(?:Bricolage\+Grotesque|Instrument\+Sans|DM\+Sans|Poppins)(?::[^&"\']*)?', INTER_URL, t)
    # the same Inter family twice in one link -> once
    while re.search(r'family=Inter[^&"\']*&family=Inter[^&"\']*', t):
        t = re.sub(r'(family=Inter[^&"\']*)&family=Inter[^&"\']*', r'\1', t, count=1)
    # quoted names in CSS and inline styles
    t = re.sub(r'([\'"])(?:%s)\1' % OLD, "'Inter'", t)
    # unquoted, inside a quoted attribute or a plain declaration: font-family="Instrument Sans, sans-serif"
    t = re.sub(r'(font-family\s*[:=]\s*["\']?)(?:%s)(?=\s*[,;"\'])' % OLD, r'\1Inter', t)
    # 'Inter', 'Inter' -> 'Inter'
    t = re.sub(r"'Inter',\s*'Inter'", "'Inter'", t)
    if t != raw:
        old_lines, new_lines = raw.splitlines(), t.splitlines()
        n = 0
        print('%s' % p.as_posix())
        for a, b in zip(old_lines, new_lines):
            if a != b:
                n += 1
                print('   - ' + a.strip()[:150])
                print('   + ' + b.strip()[:150])
        if len(old_lines) != len(new_lines):
            print('   (line count changed: %d -> %d)' % (len(old_lines), len(new_lines)))
        changed_total += 1
        if not DRY:
            p.write_bytes(t.encode('utf-8'))
left = []
for p in files:
    for i, line in enumerate((p.read_bytes().decode('utf-8', errors='ignore') if DRY else p.read_bytes().decode('utf-8', errors='ignore')).splitlines(), 1):
        if re.search(OLD, line):
            left.append('%s:%d %s' % (p.as_posix(), i, line.strip()[:120]))
print('\nFILES CHANGED: %d%s' % (changed_total, '  (dry run)' if DRY else ''))
if DRY:
    print('(still lists old fonts because nothing was written)')
print('OLD FONT NAMES STILL IN FILES: %d' % len(left))
for l in left[:30]:
    print('   ' + l)
