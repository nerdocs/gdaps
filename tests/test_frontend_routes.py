"""Tests for the client route path rules.

Pure string handling — no request, no app registry, no Django.
"""

import pytest

from gdaps.frontend.routes import (
    CATCHALL,
    LITERAL,
    PARAM,
    PathError,
    normalize_path,
    segment_kinds,
)


@pytest.mark.parametrize(
    "path,expected",
    [
        ("/", "/"),
        ("/patients", "/patients"),
        ("/patients/", "/patients"),
        ("/patients/:patientId", "/patients/:patientId"),
        ("/patients/:patientId/", "/patients/:patientId"),
        ("/files/*rest", "/files/*rest"),
    ],
)
def test_normalize_path(path, expected):
    assert normalize_path(path) == expected


@pytest.mark.parametrize(
    "path",
    [
        "patients",  # no leading slash
        "",
        "/patients//detail",  # empty segment
        "/patients/:1bad",  # parameter name is not an identifier
        "/patients/:",  # no name at all
        "/patients/*",
        "/patients/*rest/more",  # catch-all before the last segment
    ],
)
def test_invalid_paths_are_rejected(path):
    with pytest.raises(PathError):
        normalize_path(path)


def test_matching_is_case_sensitive():
    # Nothing is folded — "/Patients" and "/patients" stay two routes.
    assert normalize_path("/Patients") != normalize_path("/patients")


@pytest.mark.parametrize(
    "path,expected",
    [
        ("/", ()),
        ("/patients", (LITERAL,)),
        ("/patients/new", (LITERAL, LITERAL)),
        ("/patients/:id", (LITERAL, PARAM)),
        ("/patients/*rest", (LITERAL, CATCHALL)),
    ],
)
def test_segment_kinds(path, expected):
    assert segment_kinds(path) == expected


def test_segment_kinds_order_static_before_dynamic_before_catchall():
    paths = ["/patients/*rest", "/patients/:id", "/patients/new"]
    assert sorted(paths, key=segment_kinds) == [
        "/patients/new",
        "/patients/:id",
        "/patients/*rest",
    ]
