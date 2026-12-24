"""Phase 20B-2: Live page wiring. Static checks, no DB and no browser: reads files only."""
import os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from charts.registry import ENABLED

rows = []


def check(label, got, expected):
    ok = got == expected
    rows.append(('PASS' if ok else 'FAIL', label, got, expected))


def read(*parts):
    path = os.path.join(ROOT, *parts)
    if not os.path.exists(path):
        return None
    with open(path, encoding='utf-8') as fh:
        return fh.read()


engine = read('static', 'js', 'live_charts.js')
data_js = read('static', 'js', 'live_data.js')
html = read('templates', 'live_data.html')
cons = read('streaming', 'consumers.py')
guide = read('static', 'js', 'chart_guide.js')
viewer = read('static', 'js', 'file_viewer.js')
rec = read('static', 'js', 'live_record.js')
for label, text in (('live_charts.js', engine), ('live_data.js', data_js), ('live_data.html', html),
                    ('consumers.py', cons), ('chart_guide.js', guide), ('file_viewer.js', viewer)):
    check(f'{label} exists', text is not None, True)
if None in (engine, data_js, html, cons, guide, viewer):
    print('missing file(s), stopping')
    sys.exit(1)

block = re.search(r'const GROUPS = \[(.*?)\n    \];', engine, re.S)
lists = re.findall(r"\[\s*'[^']+'\s*,\s*\[([^\]]*)\]\s*\]", block.group(1)) if block else []
supported = re.findall(r"'(\w+)'", ' '.join(lists))
check('live: chart types found', len(supported) > 10, True)
check('live: types unique', len(supported), len(set(supported)))
check('live: every type is a real chart type', sorted(set(supported) - ENABLED), [])
guided = set(re.findall(r"^\s+(\w+): \['", guide, re.M))
check('live: every type has a guide text', sorted(set(supported) - guided), [])
need_many = {'stacked', 'combo', 'stacked_area', 'dual_line', 'bubble', 'bullet', 'gantt'}
check('live: no multi-column type offered', sorted(set(supported) & need_many), [])

select = re.search(r'<select id="liveChartType".*?</select>', html, re.S)
options = re.findall(r'<option value="(\w+)"', select.group(0)) if select else []
check('live page: select lists exactly the supported types', sorted(options), sorted(supported))
check('live page: uses the shared chart scripts', "partials/chart_scripts.html" in html, True)
check('live page: old live_style.js is gone', 'live_style.js' in html, False)
check('live page: live_charts.js loads before live_data.js', 0 <= html.find('js/live_charts.js') < html.find('js/live_data.js'), True)
check('live page: View file, row range and Share image present', all(k in html for k in ('id="viewFileBtn"', 'id="liveRowFrom"', 'id="liveRowTo"', 'id="shareImageBtn"', 'id="chartGuide"')), True)
check('live page: file_viewer.css linked', 'css/file_viewer.css' in html, True)

check('live_data.js: handles stream_finished', "'stream_finished'" in data_js, True)
check('live_data.js: API test success handled (old code listened on error)', "socket.on('api_test_success'" in data_js, True)
check('live_data.js: sends the row range', "payload.row_from" in data_js and "payload.row_to" in data_js, True)
check('live_data.js: provides the file for View file', 'getViewFileDataset' in data_js, True)


# Phase 24: table, box plot, video recording
check('live_record.js exists', rec is not None, True)
rec = rec or ''
check('live: table and box plot offered', {'table', 'boxplot'} <= set(supported), True)
check('live page: record button and timer present', all(k in html for k in ('id="recordBtn"', 'id="recTimer"')), True)
check('live page: live_record.js loads before live_data.js', 0 <= html.find('js/live_record.js') < html.find('js/live_data.js'), True)
check('live_data.js: records with LiveRecorder + sharp scale', 'LiveRecorder.start' in data_js and 'controller.setScale' in data_js, True)
check('live_charts.js: setScale exists and build() applies it', 'setScale: function' in engine and 'cfg.options.devicePixelRatio = ctl.dpr' in engine, True)
mimes = re.search(r'const MIMES = \[(.*?)\];', rec, re.S)
check('live_record.js: mime order vp9, vp8, webm, mp4', re.findall(r"'(video/[^']+)'", mimes.group(1)) if mimes else [], ['video/webm;codecs=vp9', 'video/webm;codecs=vp8', 'video/webm', 'video/mp4'])
check('live_record.js: high bitrate + fixed size + duration cap', all(k in rec for k in ('videoBitsPerSecond', 'comp.width = W', 'MAX_SECONDS')), True)

import json, subprocess
try:
    run = subprocess.run(['node', os.path.join(ROOT, 'tools', 'live_shapes_smoke.js')], capture_output=True, text=True, timeout=30)
    smoke = json.loads(run.stdout)
except Exception:
    smoke = {}
check('shapes smoke: box plot, 8 values', smoke.get('box'), {'labels': ['Last 8 values'], 'stats': [10, 11, 12, 13.25, 14], 'outliers': [[50]]})
check('shapes smoke: box plot, window of 5', smoke.get('window5'), {'labels': ['Last 5 values'], 'stats': [11, 12, 13, 14, 14], 'outliers': [[50]]})
check('shapes smoke: table, newest first', smoke.get('table3'), {'labels': ['8', '7', '6'], 'cols': ['Label', 'Value'], 'label': ['L8', 'L7', 'L6'], 'value': [50, 11, 14]})

check('consumers.py: row range', "row_from" in cons and "to_row_number" in cons, True)
check('consumers.py: tells the browser when a stream ends', cons.count("'stream_finished'") >= 2, True)
check('file_viewer.js works on the Live page', 'getViewFileDataset' in viewer, True)

w = max(len(r[1]) for r in rows)
for res, label, got, exp in rows:
    if res == 'FAIL':
        print(f'{res:<5} {label:<{w}} {got}  {exp}')
fails = [r for r in rows if r[0] == 'FAIL']
print(f"\n{len(rows)} checks, {len(fails)} FAIL")