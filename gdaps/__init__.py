import sys
import logging

logger = logging.getLogger(__file__)

if sys.version_info >= (3,8):
    from importlib.metadata import version
else:
    logger.warning("builtin importlib is not available. Python 3.8 is recommended.")
    try:
        from importlib_metadata import version
    except ImportError:
        logger.critical("Please install importlib_metadata or use Python>=3.8.")
        exit(1)




default_app_config = "gdaps.apps.GdapsConfig"
__version__ = version("gdaps")
