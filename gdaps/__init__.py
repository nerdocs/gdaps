__all__ = ["__version__"]

try:
    from importlib.metadata import version as _version
except ImportError:
    # < Python 3.8
    from importlib_metadata import version as _version

default_app_config = "gdaps.apps.GdapsConfig"
__version__ = _version("gdaps")
