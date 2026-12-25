"""Shared by the load scripts. Only your own machine can be a target."""
import json
import os
import sys
from urllib.parse import urlparse

HOST = os.environ.get('LOAD_HOST', 'http://127.0.0.1:8000')
if urlparse(HOST).hostname not in ('127.0.0.1', 'localhost') and os.environ.get('LOAD_HOST_IS_MINE') != '1':
    sys.exit('Load test only your own server. For your own staging host set LOAD_HOST_IS_MINE=1.')

FILE = os.path.join(os.path.dirname(__file__), 'sessions.json')


def sessions():
    with open(FILE) as handle:
        return json.load(handle)
