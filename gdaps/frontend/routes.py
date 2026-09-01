"""The path rules for client-side routes contributed by plugins.

Kept free of Django imports on purpose: parsing and ordering a route pattern is
pure string handling, so it stays unit-testable without a request or a ready app
registry.

The syntax is the lowest common denominator of the client routers GDAPS does not
want to pick between — ``:param`` for exactly one segment, ``*rest`` for a
catch-all. GDAPS neither translates nor validates the *values*: it publishes the
pattern as written and lets the host's router match it.
"""

import re

#: A parameter or catch-all name: an identifier, so every router accepts it.
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

#: Segment kinds, in ascending order of "matches anything". Used as the sort key
#: that makes static beat dynamic beat catch-all.
LITERAL = 0
PARAM = 1
CATCHALL = 2


class PathError(ValueError):
    """A route pattern violates the path syntax."""


def normalize_path(path: str) -> str:
    """Return the canonical form of ``path``, or raise :class:`PathError`.

    Normalisation is only the trailing slash: ``/patients/`` and ``/patients``
    are the same route and must produce the same entry, while the root ``/``
    stays ``/``.

    Raises:
        PathError: If the pattern does not start with ``/``, contains an empty
            segment, carries a malformed ``:param`` / ``*rest`` name, or places
            a catch-all anywhere but last.
    """
    if not isinstance(path, str) or not path.startswith("/"):
        raise PathError(f"path {path!r} does not start with '/'")

    normalized = path.rstrip("/") or "/"
    segments = _segments(normalized)

    for index, segment in enumerate(segments):
        if not segment:
            raise PathError(f"path {path!r} contains an empty segment")
        if segment.startswith(":") or segment.startswith("*"):
            if not _NAME.fullmatch(segment[1:]):
                raise PathError(
                    f"path {path!r} has a malformed parameter name {segment!r}"
                )
        if segment.startswith("*") and index != len(segments) - 1:
            raise PathError(
                f"path {path!r} uses the catch-all {segment!r} before its last "
                f"segment; a catch-all may only come last"
            )

    return normalized


def segment_kinds(path: str) -> tuple[int, ...]:
    """Return the kind of every segment of an already normalized ``path``.

    Comparing these tuples lexicographically *is* the usual routing precedence:
    at the first segment where two patterns differ, a literal wins over a
    parameter and a parameter wins over a catch-all — so ``/patients/new``
    sorts before ``/patients/:id`` before ``/patients/*rest``.
    """
    kinds = []
    for segment in _segments(path):
        if segment.startswith(":"):
            kinds.append(PARAM)
        elif segment.startswith("*"):
            kinds.append(CATCHALL)
        else:
            kinds.append(LITERAL)
    return tuple(kinds)


def _segments(normalized: str) -> list[str]:
    """Split a normalized path into segments; the root has none."""
    if normalized == "/":
        return []
    return normalized[1:].split("/")
