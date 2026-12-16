"""Phase 33 B3: group websocket (push). Real DB, Django test Client, WebsocketCommunicator (InMemory layer).
Run: python tools\\test_group_ws.py"""
import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()
from django.conf import settings as _settings
_settings.ALLOWED_HOSTS = list(_settings.ALLOWED_HOSTS) + ['testserver']   # the Django test Client uses host 'testserver'

from channels.db import database_sync_to_async as dbs
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.db import transaction
from django.test import Client
from django.utils import timezone
from unittest import mock

import groups.routing
from charts.models import Chart
from datasets.models import Dataset
from groups import activity, push
from groups.models import ChartShare, Group, GroupActivity, GroupMessage, GroupPresence, Membership

User = get_user_model()
APP = URLRouter(groups.routing.websocket_urlpatterns)
RESULTS = {'n': 0, 'fail': 0}


def check(label, got, expected):
    RESULTS['n'] += 1
    ok = got == expected
    if not ok:
        RESULTS['fail'] += 1
    print(('ok   ' if ok else 'FAIL ') + label + ('' if ok else f'  got={got!r} expected={expected!r}'))


def pre_clean():
    Group.objects.filter(name='zz_test_group').delete()
    User.objects.filter(username__startswith='zz_test_').delete()


async def drain(*comms):
    """Throw away events that are waiting (each socket may hold some)."""
    for comm in comms:
        while not await comm.receive_nothing(0.15):
            await comm.receive_output(timeout=1)


async def open_socket(gid, user):
    comm = WebsocketCommunicator(APP, f'/ws/group/{gid}/')
    comm.scope['user'] = user
    connected, _ = await comm.connect()
    return comm, connected


async def next_event(comm, timeout=1.0):
    return await comm.receive_json_from(timeout=timeout)


async def expect_none(comm, timeout=0.3):
    """True if nothing arrives. receive_nothing keeps the app alive (a timeout in receive_from kills it)."""
    return await comm.receive_nothing(timeout)


async def close_code(comm):
    """Read output until the server closes the socket. Returns the close code."""
    try:
        while True:
            out = await comm.receive_output(timeout=2)
            if out['type'] == 'websocket.close':
                return out.get('code')
    except asyncio.TimeoutError:
        return None


async def open_user_socket(user):
    comm = WebsocketCommunicator(APP, '/ws/user/')
    comm.scope['user'] = user
    connected, _ = await comm.connect()
    return comm, connected


async def post(client, url, body=None):
    return await dbs(client.post)(url, data=json.dumps(body or {}), content_type='application/json')


async def main():
    await dbs(pre_clean)()   # rows left by a crashed run
    mk = dbs(User.objects.create_user)   # email is unique in this project: give each user one
    owner = await mk(username='zz_test_owner', email='zz_test_owner@example.test', password='pw')
    member = await mk(username='zz_test_member', email='zz_test_member@example.test', password='pw')
    viewer = await mk(username='zz_test_viewer', email='zz_test_viewer@example.test', password='pw')
    outsider = await mk(username='zz_test_outsider', email='zz_test_outsider@example.test', password='pw')
    group = await dbs(Group.objects.create)(name='zz_test_group', owner=owner)
    for u, r in ((owner, 'owner'), (member, 'member'), (viewer, 'viewer')):
        await dbs(Membership.objects.create)(group=group, user=u, role=r)
    gid = group.id
    c_owner, c_viewer, c_anon = Client(), Client(), Client()
    await dbs(c_owner.force_login)(owner)
    await dbs(c_viewer.force_login)(viewer)
    socks = []
    try:
        # --- connect rules ---
        comm, ok = await open_socket(gid, AnonymousUser())
        check('anon is refused', ok, False)
        comm, ok = await open_socket(gid, outsider)
        check('outsider is refused', ok, False)
        comm, ok = await open_socket(99999, owner)
        check('unknown group is refused', ok, False)
        s_member, ok = await open_socket(gid, member)
        socks.append(s_member)
        check('member connects', ok, True)
        check('member gets ready with own username', await next_event(s_member),
              {'event': 'ready', 'data': {'username': 'zz_test_member'}})
        s_viewer, ok = await open_socket(gid, viewer)
        socks.append(s_viewer)
        check('viewer connects (read only)', ok, True)
        await next_event(s_viewer)

        # --- chat push ---
        r = await post(c_owner, f'/group-message-send/{gid}', {'body': 'hello'})
        mid = json.loads(r.content)['message']['id']
        check('owner send = 200', r.status_code, 200)
        check('member receives chat.message with id only', await next_event(s_member),
              {'event': 'chat.message', 'data': {'id': mid}})
        check('viewer receives chat.message too', await next_event(s_viewer),
              {'event': 'chat.message', 'data': {'id': mid}})
        r = await post(c_viewer, f'/group-message-send/{gid}', {'body': 'nope'})
        check('viewer send = 403', r.status_code, 403)
        check('viewer send pushes nothing', await expect_none(s_member), True)
        r = await post(c_owner, f'/group-chat-delete/{gid}/{mid}')
        check('owner delete = 200', r.status_code, 200)
        check('member receives chat.deleted', await next_event(s_member),
              {'event': 'chat.deleted', 'data': {'id': mid}})
        await next_event(s_viewer)

        # --- comment push (group chart page) ---
        ds = await dbs(Dataset.objects.create)(owner=owner, filename='zz_test_none.csv', original_filename='zz_test.csv',
                                               file_size=1, rows=1, columns=1)
        chart = await dbs(Chart.objects.create)(owner=owner, dataset=ds, title='zz_test chart', chart_type='bar')
        await dbs(ChartShare.objects.create)(group=group, chart=chart, shared_by=owner)
        r = await post(c_owner, f'/group-comment-add/{gid}/{chart.id}', {'body': 'hello'})
        check('comment add = 200', r.status_code, 200)
        cid = json.loads(r.content)['comment']['id']
        check('member receives activity.new (comment is logged)', await next_event(s_member),
              {'event': 'activity.new', 'data': {}})
        check('member receives comment.added with chart_id and id', await next_event(s_member),
              {'event': 'comment.added', 'data': {'chart_id': chart.id, 'id': cid}})
        check('viewer receives activity.new', await next_event(s_viewer), {'event': 'activity.new', 'data': {}})
        check('viewer receives comment.added too', await next_event(s_viewer),
              {'event': 'comment.added', 'data': {'chart_id': chart.id, 'id': cid}})
        r = await post(c_viewer, f'/group-comment-add/{gid}/{chart.id}', {'body': 'nope'})
        check('viewer comment = 403', r.status_code, 403)
        check('viewer comment pushes nothing', await expect_none(s_member), True)
        r = await post(c_owner, f'/group-comment-edit/{gid}/{cid}', {'body': 'changed'})
        check('comment edit = 200', r.status_code, 200)
        check('member receives comment.edited', await next_event(s_member),
              {'event': 'comment.edited', 'data': {'chart_id': chart.id, 'id': cid}})
        await next_event(s_viewer)
        r = await post(c_owner, f'/group-comment-edit/{gid}/{cid}', {'body': 'changed'})
        check('edit with the same text pushes nothing', await expect_none(s_member), True)
        r = await post(c_owner, f'/group-comment-delete/{gid}/{cid}')
        check('comment delete = 200', r.status_code, 200)
        check('member receives comment.deleted', await next_event(s_member),
              {'event': 'comment.deleted', 'data': {'chart_id': chart.id, 'id': cid}})
        await next_event(s_viewer)

        # --- activity push ---
        def log_in_atomic():
            """activity.log inside a transaction: the push must wait for the commit."""
            with mock.patch.object(push, 'notify') as spy:
                with transaction.atomic():
                    activity.log(gid, owner, 'member_joined')
                    inside = spy.call_count
                return inside, spy.call_count
        check('activity push waits for the commit', await dbs(log_in_atomic)(), (0, 1))
        await dbs(activity.log)(gid, owner, 'member_joined')
        check('activity.log pushes activity.new', await next_event(s_member), {'event': 'activity.new', 'data': {}})
        await next_event(s_viewer)
        check('activity row was written', await dbs(GroupActivity.objects.filter(group_id=gid, verb='member_joined').count)(), 2)
        with mock.patch.object(push, 'notify', side_effect=RuntimeError('layer down')):
            await dbs(activity.log)(gid, owner, 'member_left')
        check('activity.log survives a failing push', await dbs(GroupActivity.objects.filter(group_id=gid, verb='member_left').count)(), 1)

        # --- user socket: unread.changed for the navbar and the Groups list ---
        comm, ok = await open_user_socket(AnonymousUser())
        check('user socket: anon is refused', ok, False)
        u_member, ok = await open_user_socket(member); socks.append(u_member)
        check('user socket: member connects', ok, True)
        u_outsider, ok = await open_user_socket(outsider); socks.append(u_outsider)
        u_owner, ok = await open_user_socket(owner); socks.append(u_owner)
        r = await post(c_owner, f'/group-message-send/{gid}', {'body': 'unread test'})
        check('chat send = 200', r.status_code, 200)
        check('member user socket gets unread.changed', await next_event(u_member),
              {'event': 'unread.changed', 'data': {'group_id': gid}})
        check('owner (the sender) user socket gets it too', await next_event(u_owner),
              {'event': 'unread.changed', 'data': {'group_id': gid}})
        check('outsider user socket gets nothing', await expect_none(u_outsider), True)
        await next_event(s_member); await next_event(s_viewer)   # the group sockets got chat.message
        await dbs(activity.log)(gid, owner, 'member_joined')
        check('activity.log also sends unread.changed', await next_event(u_member),
              {'event': 'unread.changed', 'data': {'group_id': gid}})
        await next_event(u_owner); await next_event(s_member); await next_event(s_viewer)
        c_member = Client(); await dbs(c_member.force_login)(member)
        r = await dbs(c_member.get)('/groups-unread-total')
        data = json.loads(r.content)
        check('unread total: success and per group numbers', (data['success'], str(gid) in data['by_group']), (True, True))
        check('unread total = sum of per group numbers', data['total'], sum(data['by_group'].values()))
        check('member has unread (owner wrote)', data['by_group'][str(gid)] >= 1, True)
        r = await dbs(c_owner.get)('/groups-unread-total')
        check('owner own actions do not count', json.loads(r.content)['by_group'][str(gid)], 0)
        r = await dbs(Client().get)('/groups-unread-total')
        check('unread total: anon = 302', r.status_code, 302)
        r = await dbs(c_owner.post)('/groups-unread-total')
        check('unread total: POST = 405', r.status_code, 405)
        with mock.patch('groups.push.get_channel_layer', side_effect=RuntimeError('layer down')):
            r = await post(c_owner, f'/group-message-send/{gid}', {'body': 'push down'})
        check('send works when the unread push fails', r.status_code, 200)
        await expect_none(u_member)

        # --- push must never break a request ---
        with mock.patch('groups.push.get_channel_layer', side_effect=RuntimeError('layer down')):
            r = await post(c_owner, f'/group-message-send/{gid}', {'body': 'still works'})
        check('send works when push raises', r.status_code, 200)
        check('message saved when push raises', await dbs(GroupMessage.objects.filter(body='still works').count)(), 1)
        check('no push while layer is down', await expect_none(s_member), True)

        # --- presence push ---
        r = await post(c_owner, f'/group-presence/{gid}', {})
        check('beat = 200', r.status_code, 200)
        ev = await next_event(s_member)
        check('first beat pushes presence.changed', ev['event'], 'presence.changed')
        check('viewers list has owner, no "you" key', ev['data']['viewers'], [{'username': 'zz_test_owner', 'chart_id': None}])
        await next_event(s_viewer)
        await post(c_owner, f'/group-presence/{gid}', {})
        check('same beat again pushes nothing', await expect_none(s_member), True)
        s_owner, ok = await open_socket(gid, owner)
        socks.append(s_owner)
        await next_event(s_owner)
        check('owner socket connects', ok, True)
        r = await post(c_owner, f'/group-presence/{gid}', {'leave': True})
        ev = await next_event(s_member)
        check('leave pushes presence.changed', (ev['event'], ev['data']['viewers']), ('presence.changed', []))
        await next_event(s_viewer)
        await post(c_owner, f'/group-presence/{gid}', {})
        await next_event(s_member)
        await next_event(s_viewer)
        await next_event(s_owner)
        # tab closes -> row gone and everyone told
        await s_owner.disconnect()
        socks.remove(s_owner)
        ev = await next_event(s_member)
        check('owner socket closes -> presence.changed without owner', (ev or {}).get('data', {}).get('viewers'), [])
        await next_event(s_viewer)   # viewer also got that presence.changed: drain it
        check('owner presence row deleted', await dbs(GroupPresence.objects.filter(group_id=gid, user=owner).count)(), 0)

        # --- anon + wrong method ---
        r = await dbs(c_anon.post)(f'/group-message-send/{gid}', data='{}', content_type='application/json')
        check('anon send = 302', r.status_code, 302)
        r = await dbs(c_anon.post)(f'/group-presence/{gid}', data='{}', content_type='application/json')
        check('anon presence = 302', r.status_code, 302)
        r = await dbs(c_anon.post)(f'/group-chat-delete/{gid}/1', data='{}', content_type='application/json')
        check('anon delete = 302', r.status_code, 302)
        r = await dbs(c_owner.get)(f'/group-message-send/{gid}')
        check('GET send = 405', r.status_code, 405)
        r = await dbs(c_owner.get)(f'/group-presence/{gid}')
        check('GET presence = 405', r.status_code, 405)
        r = await dbs(c_owner.get)(f'/group-chat-delete/{gid}/1')
        check('GET delete = 405', r.status_code, 405)
        # socket takes no commands
        await s_member.send_json_to({'event': 'chat.message', 'data': {'id': 1}})
        check('socket ignores client messages', await expect_none(s_viewer), True)

        # --- kick: removal, leave and delete close the socket with code 4403 ---
        s_owner2, ok = await open_socket(gid, owner); socks.append(s_owner2)
        await next_event(s_owner2)
        await drain(s_viewer, s_owner2, s_member)
        member_row = await dbs(Membership.objects.get)(group_id=gid, user=member)
        r = await dbs(c_owner.post)(f'/group-member-remove/{gid}/{member.id}', data='{}', content_type='application/json')
        check('owner removes member = 200', r.status_code, 200)
        check('removed member: socket closed with 4403', await close_code(s_member), 4403)
        socks.remove(s_member)
        check('removed member: viewer socket stays open (still gets activity.new)', await next_event(s_viewer),
              {'event': 'activity.new', 'data': {}})
        await drain(u_member, s_owner2)   # the removal's own activity push reached the member before the row was deleted
        r = await dbs(c_viewer.post)(f'/leave-group/{gid}', data='{}', content_type='application/json')
        check('viewer leaves = 200', r.status_code, 200)
        check('leaver: socket closed with 4403', await close_code(s_viewer), 4403)
        socks.remove(s_viewer)
        check('removed member gets no more unread pushes', await expect_none(u_member), True)
        check('owner socket stays open after others leave', await next_event(s_owner2),
              {'event': 'activity.new', 'data': {}})
        r = await dbs(c_owner.delete)(f'/delete-group/{gid}')
        check('owner deletes group = 200', r.status_code, 200)
        check('group deleted: owner socket closed with 4403', await close_code(s_owner2), 4403)
        socks.remove(s_owner2)
    finally:
        for s in socks:
            try:
                await s.disconnect()
            except Exception:
                pass
        await dbs(Group.objects.filter(name='zz_test_group').delete)()
        await dbs(User.objects.filter(username__startswith='zz_test_').delete)()


asyncio.run(main())
print(f"{RESULTS['n']} checks, {RESULTS['fail']} FAIL")
