"""HTTP load: signed-in people who open pages, look at charts and build queries."""
import itertools
import secrets
import string

from locust import HttpUser, between, task

from common import HOST, sessions

ACCOUNTS = itertools.cycle(sessions())


class Person(HttpUser):
    host = HOST
    wait_time = between(1, 4)

    def on_start(self):
        me = next(ACCOUNTS)
        self.dataset, self.chart = me['dataset'], me['chart']
        token = ''.join(secrets.choice(string.ascii_letters) for _ in range(32))
        # Cookie is sent as a header: with DEBUG off the cookies are "Secure" and the test server is plain http.
        self.client.headers.update({
            'Cookie': f"sessionid={me['session']}; csrftoken={token}",
            'X-CSRFToken': token,
            'X-Forwarded-Proto': 'https',
            'Referer': HOST.replace('http://', 'https://') + '/',
            'Origin': HOST.replace('http://', 'https://'),
        })

    def get(self, url, name):
        with self.client.get(url, name=name, allow_redirects=False, catch_response=True) as reply:
            if reply.status_code != 200:   # a redirect to the login page is a failure too
                reply.failure(f'status {reply.status_code}')

    @task(3)
    def dashboard(self):
        self.get('/dashboard', 'dashboard')

    @task(3)
    def charts(self):
        self.get('/charts', 'charts page')

    @task(6)
    def chart_data(self):
        self.get(f'/chart-data/{self.chart}', 'chart data')

    @task(4)
    def query(self):
        body = {'x': 'region', 'series': [{'column': 'sales', 'agg': 'sum'}]}
        self.client.post(f'/dataset-data/{self.dataset}', json=body, name='builder query')

    @task(1)
    def rows(self):
        self.get(f'/dataset-rows/{self.dataset}?page=3', 'file viewer rows')

    @task(1)
    def landing(self):
        self.get('/', 'landing')
