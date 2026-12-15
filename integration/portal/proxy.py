"""HTTP reverse-proxy and in-process WSGI dispatch helpers for EduSphere modules."""

import http.client
from io import BytesIO
from urllib.parse import urlparse
from flask import Response, render_template, request

HOP_BY_HOP_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "host",
}


def dispatch_in_process(sub_app, module_key: str, subpath: str = "") -> Response:
    """Invoke a mounted module Flask app directly in-process (for Vercel / single-process WSGI)."""
    raw_body = request.get_data()
    environ = dict(request.environ)
    environ["SCRIPT_NAME"] = f"/{module_key}"
    environ["PATH_INFO"] = "/" + subpath.lstrip("/")
    environ["HTTP_X_FORWARDED_PREFIX"] = f"/{module_key}"
    environ["wsgi.input"] = BytesIO(raw_body)
    environ["CONTENT_LENGTH"] = str(len(raw_body))

    captured_status = "200 OK"
    captured_headers: list[tuple[str, str]] = []

    def start_response(status, headers, exc_info=None):
        nonlocal captured_status, captured_headers
        captured_status = status
        captured_headers = list(headers)

    body_chunks = sub_app.wsgi_app(environ, start_response)
    try:
        resp_bytes = b"".join(body_chunks)
    finally:
        if hasattr(body_chunks, "close"):
            body_chunks.close()

    status_code = int(captured_status.split(" ", 1)[0])
    flask_resp = Response(resp_bytes, status=status_code)
    for key, value in captured_headers:
        if key.lower() == "content-length":
            continue
        if key.lower() == "set-cookie":
            flask_resp.headers.add("Set-Cookie", value)
        else:
            flask_resp.headers[key] = value
    return flask_resp


def forward_to_module(backend_base_url: str, module_key: str, subpath: str = "") -> Response:
    """Forward the current HTTP request to a standalone module service with X-Forwarded-Prefix."""
    parsed = urlparse(backend_base_url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 80

    target_path = "/" + subpath.lstrip("/")
    if request.query_string:
        target_path += "?" + request.query_string.decode("utf-8", errors="ignore")

    headers = {}
    for key, value in request.headers.items():
        if key.lower() not in HOP_BY_HOP_HEADERS:
            headers[key] = value
    headers["Host"] = f"{host}:{port}"
    headers["X-Forwarded-Prefix"] = f"/{module_key}"
    headers["X-Forwarded-Host"] = request.host
    headers["X-Forwarded-Proto"] = request.scheme

    body = request.get_data() if request.method in {"POST", "PUT", "PATCH"} else None

    conn = http.client.HTTPConnection(host, port, timeout=15)
    try:
        conn.request(request.method, target_path, body=body, headers=headers)
        backend_resp = conn.getresponse()
        resp_body = backend_resp.read()
        raw_headers = backend_resp.getheaders()
        status = backend_resp.status
    except OSError:
        return Response(
            render_template(
                "error.html",
                code=503,
                message=(
                    f"The {module_key} service ({backend_base_url}) is currently offline. "
                    f"Run root app.py for single-process mode or start {module_key} on port {port}."
                ),
            ),
            status=503,
        )
    finally:
        conn.close()

    flask_resp = Response(resp_body, status=status)
    for key, value in raw_headers:
        if key.lower() in HOP_BY_HOP_HEADERS or key.lower() == "content-length":
            continue
        if key.lower() == "set-cookie":
            flask_resp.headers.add("Set-Cookie", value)
        elif key.lower() == "location":
            if value.startswith(backend_base_url):
                value = f"/{module_key}" + value[len(backend_base_url):]
            flask_resp.headers["Location"] = value
        else:
            flask_resp.headers[key] = value

    return flask_resp
