"""NBA Tools data and application infrastructure."""

from importlib.metadata import PackageNotFoundError, version

__all__ = ["__version__"]

try:
    __version__ = version("nbatools")
except PackageNotFoundError:
    try:
        __version__ = version("nbatools-serving")
    except PackageNotFoundError:
        __version__ = "uninstalled"
