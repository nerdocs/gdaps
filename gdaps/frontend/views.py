"""Views serving the frontend registry and the plugin bundles.

Both are gated on the plugin's live state. Bundles in particular are *not*
static files: they are deliberately kept out of ``collectstatic``'s reach and
delivered only through :func:`bundle`, so a disabled plugin's code stops being
fetchable the moment it is switched off.
"""

import logging
import mimetypes
from pathlib import Path

from django.apps import apps as django_apps
from django.http import (
    FileResponse,
    Http404,
    HttpResponse,
    HttpResponseNotModified,
    JsonResponse,
)

from gdaps import state
from gdaps.conf import gdaps_settings
from gdaps.frontend.registry import build

logger = logging.getLogger(__name__)

#: JavaScript must be served with a JS MIME type or the browser refuses to
#: evaluate it as a module. Do not rely on the platform mimetypes database
#: here — it is famously inconsistent for .js across distributions.
_JS_TYPES = {".js": "text/javascript", ".mjs": "text/javascript"}


def bundle_dir(app) -> Path:
    """Return the directory a plugin's built frontend bundle lives in.

    Deliberately *not* under the app's ``static/`` directory: anything below
    ``static/`` is copied out by ``collectstatic`` and then served by the web
    server directly, which would leave a disabled plugin's code publicly
    fetchable. Keeping the build output here means the only way to it is
    :func:`bundle`, which applies the gate.
    """
    return Path(app.path) / "frontend" / "dist"


def _plugin_app(label: str):
    """Return the installed app with this label, or raise Http404."""
    try:
        app = django_apps.get_app_config(label)
    except LookupError:
        raise Http404
    if not hasattr(app, "PluginMeta") or app.PluginMeta is None:
        raise Http404
    return app


def registry(request):
    """Serve the resolved component registry for the current request.

    The response is user-specific — ``is_available()`` may filter differently
    per user — so it must never end up in a shared cache. It is marked
    ``private, no-cache``: the client may store it, but has to revalidate every
    time, which makes the shell's polling cheap (a matching ``ETag`` answers
    with 304 and an empty body) without ever handing one user's registry to
    another.
    """
    document = build(request)
    etag = f'W/"{document["version"]}"'

    if request.headers.get("If-None-Match") == etag:
        response = HttpResponseNotModified()
    else:
        response = JsonResponse(document)

    response["ETag"] = etag
    response["Cache-Control"] = "private, no-cache"
    response["Vary"] = "Cookie"
    return response


def bundle(request, plugin: str, filename: str):
    """Serve a file from a plugin's built frontend bundle, if the plugin is on.

    A disabled plugin yields a plain 404 — the same response as a plugin that
    was never installed.
    """
    app = _plugin_app(plugin)
    if not state.plugin_enabled(app.name):
        raise Http404

    root = bundle_dir(app).resolve()
    try:
        target = (root / filename).resolve()
    except OSError:
        raise Http404
    # `filename` comes from the URL; resolve() collapses any "..", so this
    # comparison is what actually keeps the view inside the bundle directory.
    if not target.is_relative_to(root) or not target.is_file():
        raise Http404

    suffix = target.suffix.lower()
    content_type = _JS_TYPES.get(suffix) or (
        mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    )

    stat = target.stat()
    etag = f'"{stat.st_mtime_ns:x}-{stat.st_size:x}"'
    if request.headers.get("If-None-Match") == etag:
        response = HttpResponseNotModified()
    else:
        response = _deliver(app, filename, target, content_type)

    response["ETag"] = etag
    # Revalidate every time: the file itself rarely changes, but the gate in
    # front of it can change at any moment.
    response["Cache-Control"] = "private, max-age=0, must-revalidate"
    return response


def _deliver(app, filename: str, target: Path, content_type: str) -> HttpResponse:
    """Return the response body, offloading to the web server if configured.

    Streaming megabytes of JavaScript through Python is wasteful. With
    ``GDAPS["FRONTEND_SENDFILE"]`` set, the gate still runs in Django but the
    bytes are handed to nginx or Apache.
    """
    mode = gdaps_settings.FRONTEND_SENDFILE

    if mode == "nginx":
        # nginx resolves this against an `internal` location, so the path is a
        # URI, not a filesystem path.
        root = gdaps_settings.FRONTEND_SENDFILE_ROOT or "/"
        response = HttpResponse(content_type=content_type)
        response["X-Accel-Redirect"] = f"{root.rstrip('/')}/{app.label}/{filename}"
        return response

    if mode == "apache":
        response = HttpResponse(content_type=content_type)
        response["X-Sendfile"] = str(target)
        return response

    if mode:
        logger.warning(
            f"Unknown GDAPS['FRONTEND_SENDFILE'] value '{mode}' — expected "
            f"'nginx' or 'apache'. Serving through Django instead."
        )

    return FileResponse(target.open("rb"), content_type=content_type)
