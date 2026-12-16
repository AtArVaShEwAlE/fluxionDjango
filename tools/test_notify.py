"""Phase 33 B4: email notifications. Real DB, Django test Client, mails go to memory (locmem), none are sent.
Run: python tools\\test_notify.py"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()
from django.conf import settings as _settings
_settings.ALLOWED_HOSTS = list(_settings.ALLOWED_HOSTS) + ['testserver']   # the Django test Client uses host 'testserver'

from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client, RequestFactory

settings.MAILERS = {'default': {'BACKEND': 'django.core.mail.backends.locmem.EmailBackend'}}
settings.DEFAULT_FROM_EMAIL = 'Fluxion <noreply@example.test>'

from charts.board_models import Dashboard
from charts.models import Chart, Report
from datasets.models import Dataset
from groups import notify
from groups.models import (ChartShare, Group, GroupBoard, GroupInvite, GroupLiveBoard, GroupReport,
                           Membership)
from streaming.models import LiveCanvas

User = get_user_model()
RESULTS = {'n': 0, 'fail': 0}


def check(label, got, expected):
    RESULTS['n'] += 1
    ok = got == expected
    if not ok:
        RESULTS['fail'] += 1
    print(('ok   ' if ok else 'FAIL ') + label + ('' if ok else f'  got={got!r} expected={expected!r}'))


def cleanup():
    """Remove test rows. Runs before the test (a crashed run leaves rows) and after it."""
    Group.objects.filter(name='zz_test_group').delete()
    Dataset.objects.filter(owner__username__startswith='zz_test_').delete()   # charts go with it
    User.objects.filter(username__startswith='zz_test_').delete()


def take():
    """Return the mails sent so far as [(to, subject, body)], then clear the box."""
    out = [(m.to[0], m.subject, m.body) for m in mail.outbox]
    mail.outbox.clear()
    return out


def post(client, url, body):
    return client.post(url, data=json.dumps(body), content_type='application/json')


def mk(name, **extra):
    return User.objects.create_user(username=name, email=extra.pop('email', f'{name}@example.test'), password='pw', **extra)


def main():
    mail.outbox = []
    cleanup()
    try:
        owner = mk('zz_test_owner')
        ann = mk('zz_test_ann', full_name='Ann Lee')
        bob = mk('zz_test_bob')
        off = mk('zz_test_off', email_notifications=False)
        blank = mk('zz_test_blank', email='')
        stranger = mk('zz_test_stranger')
        group = Group.objects.create(name='zz_test_group', owner=owner)
        for u, r in ((owner, 'owner'), (ann, 'member'), (bob, 'member'), (off, 'member'), (blank, 'viewer')):
            Membership.objects.create(group=group, user=u, role=r)
        ds = Dataset.objects.create(owner=owner, filename='zz_test_none.csv', original_filename='zz_test.csv',
                                    file_size=1, rows=1, columns=1)
        chart = Chart.objects.create(owner=owner, dataset=ds, title='Sales\nby region', chart_type='bar')
        ChartShare.objects.create(group=group, chart=chart, shared_by=owner)
        req = RequestFactory().get('/')
        # --- invite ---
        inv = GroupInvite.objects.create(group=group, created_by=owner, invited_user=stranger, role='member')
        notify.invite_received(req, inv)
        sent = take()
        check('invite: one mail', len(sent), 1)
        check('invite: goes to the invited user', sent[0][0], 'zz_test_stranger@example.test')
        check('invite: subject names actor and group', sent[0][1], 'zz_test_owner invited you to the group "zz_test_group"')
        check('invite: body has absolute link', 'http://testserver/groups' in sent[0][2], True)
        check('invite: body has the off switch link', 'http://testserver/profile' in sent[0][2], True)
        for who, label in ((off, 'switch off'), (blank, 'blank email'), (owner, 'actor himself')):
            inv2 = GroupInvite.objects.create(group=group, created_by=owner, invited_user=who, role='member')
            notify.invite_received(req, inv2)
            check(f'invite: no mail for {label}', take(), [])

        # --- mention: new comment ---
        c_ann = Client(); c_ann.force_login(ann)
        r = post(c_ann, f'/group-comment-add/{group.id}/{chart.id}',
                 {'body': 'hi @zz_test_bob and @zz_test_off and @zz_test_ann and @zz_test_stranger and @nobody'})
        check('comment add = 200', r.status_code, 200)
        sent = take()
        check('mention: only bob is mailed (not self, off, outsider, unknown)', [s[0] for s in sent], ['zz_test_bob@example.test'])
        check('mention: subject', sent[0][1], 'zz_test_ann mentioned you in the group "zz_test_group"')
        check('mention: body has chart link', f'http://testserver/group/{group.id}/chart/{chart.id}' in sent[0][2], True)
        check('mention: body has comment text', 'hi @zz_test_bob' in sent[0][2], True)
        cid = json.loads(r.content)['comment']['id']

        # --- mention: edit ---
        r = post(c_ann, f'/group-comment-edit/{group.id}/{cid}', {'body': 'hi again @zz_test_bob'})
        check('edit with the same mention = 200', r.status_code, 200)
        check('edit: same mention is not mailed again', take(), [])
        r = post(c_ann, f'/group-comment-edit/{group.id}/{cid}', {'body': 'hi @zz_test_bob and @zz_test_owner'})
        check('edit with a new mention = 200', r.status_code, 200)
        check('edit: only the NEW mention is mailed', [s[0] for s in take()], ['zz_test_owner@example.test'])
        r = post(c_ann, f'/group-comment-edit/{group.id}/{cid}', {'body': 'no mention now'})
        check('edit: removing mentions sends nothing', take(), [])

        # --- chart shared ---
        share = ChartShare.objects.get(group=group, chart=chart)
        notify.chart_shared(req, share)
        sent = take()
        check('share: members except actor, off and blank', sorted(s[0] for s in sent),
              ['zz_test_ann@example.test', 'zz_test_bob@example.test'])
        check('share: subject has no new line', '\n' in sent[0][1], False)
        check('share: subject text', sent[0][1], 'zz_test_owner shared the chart "Sales by region" in the group "zz_test_group"')
        check('share: greets by full name', sent[0][2].startswith('Hello Ann Lee,') or sent[1][2].startswith('Hello Ann Lee,'), True)

        # --- report / board / live board shared to the group (through the real views) ---
        c_owner = Client(); c_owner.force_login(owner)
        report = Report.objects.create(owner=owner, title='Q3 report')
        board = Dashboard.objects.create(owner=owner, title='Ops board')
        canvas = LiveCanvas.objects.create(owner=owner, title='Server load')
        both = ['zz_test_ann@example.test', 'zz_test_bob@example.test']
        cases = (('report', 'report', report, GroupReport, {'report': report}, f'/share-item-group/report/{report.id}'),
                 ('board', 'board', board, GroupBoard, {'board': board}, f'/share-item-group/board/{board.id}'),
                 ('live board', 'live', canvas, GroupLiveBoard, {'canvas': canvas}, f'/share-live-board-group/{canvas.id}'))
        for label, route, obj, model, lookup, url in cases:
            r = post(c_owner, url, {'group_id': group.id})
            check(f'{label} share = 200', r.status_code, 200)
            sent = take()
            check(f'{label} share: members except actor, off and blank', sorted(x[0] for x in sent), both)
            check(f'{label} share: subject', sent[0][1],
                  f'zz_test_owner shared the {label} "{obj.title}" in the group "zz_test_group"')
            row = model.objects.get(group=group, **lookup)
            check(f'{label} share: link to the group page of it',
                  f'http://testserver/group/{group.id}/{route}/{row.id}' in sent[0][2], True)
            r = post(c_owner, url, {'group_id': group.id})
            check(f'{label} share again = 200', r.status_code, 200)
            check(f'{label} share again: no second mail', take(), [])
        c_viewer = Client(); c_viewer.force_login(blank)
        vreport = Report.objects.create(owner=blank, title='Viewer report')
        r = post(c_viewer, f'/share-item-group/report/{vreport.id}', {'group_id': group.id})
        check('viewer cannot share a report = 403', r.status_code, 403)
        check('viewer share: no mail', take(), [])

        # --- a failure never breaks the request ---
        with mock.patch('groups.notify.send_mail', side_effect=RuntimeError('smtp down')):
            r = post(c_ann, f'/group-comment-add/{group.id}/{chart.id}', {'body': 'again @zz_test_bob'})
        check('comment add works when the mail fails', r.status_code, 200)
        check('no mail when the send failed', take(), [])
        with mock.patch('groups.notify.reverse', side_effect=RuntimeError('bad url')):
            r = post(c_ann, f'/group-comment-add/{group.id}/{chart.id}', {'body': 'again @zz_test_bob'})
        check('comment add works when building the mail fails', r.status_code, 200)
        check('mail text is plain (no html part)', all(not getattr(m, 'alternatives', None) for m in mail.outbox), True)
    finally:
        cleanup()


main()
print(f"{RESULTS['n']} checks, {RESULTS['fail']} FAIL")
