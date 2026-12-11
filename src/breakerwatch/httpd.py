"""Read-only JSON service for reviewers and inference consumers."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from .contracts import Violation, stable
from .workshop import Desk

ROUTES = ('/healthz', '/routes', '/risk/{line}/{trial}', '/rack/{line}', '/result/{line}/{job}',
          '/receipt/{line}/{order}', '/activity/{line}?after=0&limit=20')


class MissingRoute(Violation):
    """A reader requested an unsupported route."""


def resolve(raw):
    try:
        query = urlsplit(raw)
        options = parse_qs(query.query, max_num_fields=4, keep_blank_values=True)
    except ValueError as exc:
        raise Violation('invalid query string') from exc
    parts = query.path.strip('/').split('/')
    allowed = {'after', 'limit'} if parts[0] == 'activity' else set()
    if options.keys() - allowed or any(len(group) != 1 for group in options.values()):
        raise Violation('unknown or repeated query parameter')
    match parts:
        case ['healthz']:
            return None, {'state': 'ready'}
        case ['routes']:
            return None, {'GET': list(ROUTES)}
        case ['risk', line, trial]:
            return ('report', line, trial), None
        case ['rack', line]:
            return ('rack', line), None
        case ['result', line, job]:
            return ('job', line, job), None
        case ['receipt', line, notice]:
            return ('receipt', line, notice), None
        case ['activity', line]:
            try:
                return ('events', line, int(options.get('after', ['0'])[0]),
                        int(options.get('limit', ['20'])[0])), None
            except ValueError as exc:
                raise Violation('event cursor and limit must be integers') from exc
    raise MissingRoute('unknown reader route')


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            request, result = resolve(self.path)
            if request is not None:
                with Desk(self.server.journal) as desk:
                    result = desk.run(*request)
        except MissingRoute as exc:
            return self.send_json(404, {'error': str(exc)})
        except Violation as exc:
            return self.send_json(400, {'error': str(exc)})
        return self.send_json(200, result)

    def send_json(self, code, result):
        out = stable(result).encode('ascii')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, fmt, *args):
        if not self.server.quiet:
            super().log_message(fmt, *args)


def listener(interface, journal, quiet=False):
    http = ThreadingHTTPServer(interface, Handler)
    http.quiet = quiet
    http.journal = journal
    return http


def serve(host, port, journal):
    with listener((host, port), journal) as http:
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            return
