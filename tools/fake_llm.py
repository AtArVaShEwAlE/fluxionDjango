"""Local stand-in for the AI service, for tests. Always answers: total Sales by Region, only West."""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers['Content-Length']))
        spec = {'chart_type': 'bar', 'x': 'Region', 'y': 'Sales', 'title': 'Sales in West',
                'filters': [{'column': 'Region', 'values': ['west']}]}
        body = json.dumps({'choices': [{'message': {'content': json.dumps(spec)}}]}).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(body)


HTTPServer(('127.0.0.1', 8765), Handler).serve_forever()
