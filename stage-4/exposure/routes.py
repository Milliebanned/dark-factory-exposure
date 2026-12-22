"""Which request goes to which operation."""

import os
from urllib.parse import parse_qsl, unquote

from .errors import not_found
from .storage import canonical

class Page(bytes):
    """An HTML answer; every other body is JSON."""


# (method, path pattern, handler name); "*" stands for an id in the path
ROUTES = [
    ("GET", ("health",), "health"),
    ("GET", ("dashboard",), "dashboard"),
    ("POST", ("_test", "reset"), "reset"),
    ("GET", ("_test", "export"), "export"),
    ("POST", ("_test", "import"), "load"),
    ("POST", ("releases",), "release"),
    ("POST", ("yanks",), "yank"),
    ("POST", ("freezes",), "freeze"),
    ("POST", ("advisories",), "advisory"),
    ("POST", ("advisories", "*", "exploited"), "exploited"),
    ("POST", ("advisories", "*", "amendments"), "amend"),
    ("POST", ("advisories", "*", "withdrawal"), "withdraw"),
    ("POST", ("acceptances",), "accept"),
    ("GET", ("advisories", "*"), "get_advisory"),
    ("POST", ("deployments", "*", "scans"), "scan"),
    ("POST", ("deployments", "*", "changes"), "change"),
    ("GET", ("deployments", "*"), "get_deployment"),
    ("GET", ("exposures",), "get_exposures"),
    ("POST", ("plans",), "plan"),
    ("POST", ("tokens",), "token"),
    ("GET", ("summary",), "get_summary"),
]


with open(os.path.join(os.path.dirname(__file__), "dashboard.html"), "rb") as page:
    DASHBOARD = page.read()


def match(method, path):
    if path.startswith("/"):
        segments = path[1:].split("/")
        for route_method, pattern, name in ROUTES:
            if route_method != method or len(pattern) != len(segments):
                continue
            if all(expected in ("*", given) and given for expected, given in zip(pattern, segments)):
                target = next((unquote(g) for e, g in zip(pattern, segments) if e == "*"), None)
                return name, target
    raise not_found("unknown route")


def dispatch(service, method, url, headers, raw):
    """Answer one request as (status, body bytes); 204 has no body, the dashboard is Page."""
    path, _, query_text = url.partition("?")
    name, target = match(method, path)
    authorization = headers.get("Authorization")

    if name == "health":
        return 200, b'{"status":"ok"}'
    if name == "dashboard":
        return 200, Page(DASHBOARD)
    if name == "reset":
        service.reset(raw)
        return 204, b""
    if name == "export":
        return 200, service.export()
    if name == "load":
        service.load_export(raw)
        return 204, b""

    if method == "POST":
        status, text = service.write(name, target, path, authorization, headers.get("Idempotency-Key"), raw)
        return status, text.encode("ascii")

    query = dict(parse_qsl(query_text, keep_blank_values=True))
    if name == "get_deployment":
        answer = service.get_deployment(authorization, target, query)
    elif name == "get_advisory":
        answer = service.get_advisory(authorization, target)
    elif name == "get_exposures":
        answer = service.get_exposures(authorization, query)
    else:
        answer = service.get_summary(authorization, query)
    return 200, canonical(answer).encode("ascii")
