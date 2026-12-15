"""Phase 33 tests: comment edit (author only, edited_at, new mentions). Real DB, test users zz_test_ce* removed at the end."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

from django.test import Client
from accounts.models import User
from charts.models import Chart
from datasets.models import Dataset
from groups.models import ChartComment, ChartShare, CommentMention, Group, Membership

rows = []


def check(label, got, expected):
    exp = expected if isinstance(expected, (list, tuple, set)) else [expected]
    ok = got in exp
    rows.append((('PASS' if ok else 'FAIL'), label, got, '/'.join(map(str, exp))))
    return ok


def js(r):
    try:
        return r.json()
    except Exception:
        return {}


H = {'HTTP_HOST': 'localhost'}
JSON = 'application/json'
User.objects.filter(username__startswith='zz_test_ce').delete()
Group.objects.filter(name__startswith='ZZ comment edit').delete()
U = {n: User.objects.create_user(f'zz_test_ce{n}', f'zz_ce{n}@example.com', 'Tst-pass-12345') for n in 'abcde'}
try:
    C = {}
    for n in U:
        C[n] = Client(**H)
        C[n].force_login(U[n])
    anon = Client(**H)
    group = Group.objects.create(name='ZZ comment edit', owner=U['a'])
    other = Group.objects.create(name='ZZ comment edit 2', owner=U['a'])
    Membership.objects.create(group=group, user=U['a'], role='owner')
    Membership.objects.create(group=other, user=U['a'], role='owner')
    for n, role in (('b', 'member'), ('c', 'viewer'), ('e', 'admin')):
        Membership.objects.create(group=group, user=U[n], role=role)
    ds = Dataset.objects.create(owner=U['a'], filename='zz_ce.csv', original_filename='zz_ce.csv', file_size=1, rows=1,
                                columns=1, column_names=['x'], data_types={'x': 'int'}, preview_data=[], column_stats={})
    chart = Chart.objects.create(owner=U['a'], dataset=ds, title='ZZ chart', chart_type='bar', config={})
    ChartShare.objects.create(chart=chart, group=group, permission='view', shared_by=U['a'])
    ChartShare.objects.create(chart=chart, group=other, permission='view', shared_by=U['a'])
    gid, cid = group.id, chart.id
    ADD, LIST = f'/group-comment-add/{gid}/{cid}', f'/group-comments/{gid}/{cid}'
    EDIT = lambda i, g=gid: f'/group-comment-edit/{g}/{i}'

    def post(who, url, body):
        return C[who].post(url, json.dumps(body), content_type=JSON)

    check('model: edited_at nullable', ChartComment._meta.get_field('edited_at').null, True)

    # ---- auth + methods ----
    check('anon edit', anon.post(EDIT(1), '{}', content_type=JSON).status_code, 302)
    check('GET edit 405', C['b'].get(EDIT(1)).status_code, 405)
    check('outsider edit 404', post('d', EDIT(1), {'body': 'x'}).status_code, 404)
    check('unknown comment 404', post('b', EDIT(999999999), {'body': 'x'}).status_code, 404)

    # ---- author edits ----
    r = post('b', ADD, {'body': 'first'})
    check('member can post', r.status_code, 200)
    cb = js(r)['comment']['id']
    check('new comment: edited_at None, can_edit True', (js(r)['comment']['edited_at'], js(r)['comment']['can_edit']), [(None, True)])
    r = post('b', EDIT(cb), {'body': '  second  '})
    check('author edit 200', r.status_code, 200)
    check('body trimmed, edited_at in reply', (js(r)['comment']['body'], js(r)['comment']['edited_at'] is not None), [('second', True)])
    row = ChartComment.objects.get(pk=cb)
    check('db body', row.body, 'second')
    check('db edited_at set', row.edited_at is not None, True)
    t1 = row.edited_at
    r = post('b', EDIT(cb), {'body': 'second'})
    check('same text 200', r.status_code, 200)
    check('same text keeps edited_at', ChartComment.objects.get(pk=cb).edited_at, t1)

    # ---- list payload ----
    mine = [c for c in js(C['b'].get(LIST))['comments'] if c['id'] == cb][0]
    check('list: author can_edit + edited_at', (mine['can_edit'], mine['edited_at'] is not None), [(True, True)])
    seen = [c for c in js(C['a'].get(LIST))['comments'] if c['id'] == cb][0]
    check('list: owner cannot edit, can delete', (seen['can_edit'], seen['can_delete']), [(False, True)])

    # ---- others blocked ----
    check('owner (not author) 403', post('a', EDIT(cb), {'body': 'hack'}).status_code, 403)
    check('admin (not author) 403', post('e', EDIT(cb), {'body': 'hack'}).status_code, 403)
    check('body intact after 403', ChartComment.objects.get(pk=cb).body, 'second')
    vc = ChartComment.objects.create(chart=chart, group=group, author=U['c'], body='viewer wrote')
    check('viewer author 403', post('c', EDIT(vc.id), {'body': 'x'}).status_code, 403)
    fc = ChartComment.objects.create(chart=chart, group=group, author=None, body='ghost')
    check('former member comment 403', post('b', EDIT(fc.id), {'body': 'x'}).status_code, 403)
    oc = ChartComment.objects.create(chart=chart, group=other, author=U['b'], body='in other group')
    check('comment of other group via this group 404', post('b', EDIT(oc.id), {'body': 'x'}).status_code, 404)
    check('same comment, group b is not in 404', post('b', EDIT(oc.id, other.id), {'body': 'x'}).status_code, 404)

    # ---- validation ----
    check('empty 400', post('b', EDIT(cb), {'body': ''}).status_code, 400)
    check('spaces only 400', post('b', EDIT(cb), {'body': '   '}).status_code, 400)
    check('too long 400', post('b', EDIT(cb), {'body': 'a' * 2001}).status_code, 400)
    check('not a string 400', post('b', EDIT(cb), {'body': 5}).status_code, 400)
    check('bad json 400', C['b'].post(EDIT(cb), '{bad', content_type=JSON).status_code, 400)
    check('json list 400', C['b'].post(EDIT(cb), json.dumps([1]), content_type=JSON).status_code, 400)
    check('exactly 2000 ok', post('b', EDIT(cb), {'body': 'a' * 2000}).status_code, 200)

    # ---- mentions on edit ----
    cm = js(post('b', ADD, {'body': 'hi'}))['comment']['id']
    count = lambda n: CommentMention.objects.filter(comment_id=cm, user=U[n]).count()
    post('b', EDIT(cm), {'body': 'hi @zz_test_cec'})
    check('edit adds mention (c)', count('c'), 1)
    post('b', EDIT(cm), {'body': 'hi @zz_test_cec again'})
    check('same mention: no duplicate', count('c'), 1)
    post('b', EDIT(cm), {'body': 'hi @zz_test_cec @zz_test_cee'})
    check('new name adds mention (e)', (count('c'), count('e')), [(1, 1)])
    post('b', EDIT(cm), {'body': 'hi @zz_test_ceb @zz_test_ced'})
    check('self + outsider names: no mention', (count('b'), count('d')), [(0, 0)])

    # ---- delete still works ----
    check('author deletes own edited comment', post('b', f'/group-comment-delete/{gid}/{cm}', {}).status_code, 200)
    check('admin deletes another comment', post('e', f'/group-comment-delete/{gid}/{cb}', {}).status_code, 200)
finally:
    Group.objects.filter(name__startswith='ZZ comment edit').delete()
    User.objects.filter(username__startswith='zz_test_ce').delete()

w = max(len(r[1]) for r in rows)
for res, label, got, exp in rows:
    if res == 'FAIL':
        print(f'{res:<5} {label:<{w}} {got}  {exp}')
fails = [r for r in rows if r[0] == 'FAIL']
print(f"\n{len(rows)} checks, {len(fails)} FAIL")
