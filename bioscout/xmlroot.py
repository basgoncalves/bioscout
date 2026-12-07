"""The root element of every bioscout XML file (2026-12-03): ``<BioScout Version="<bioscout version>">``.

``Version`` records which bioscout wrote the file (provenance). Readers do not branch on it: they look for their
own element under the root (``MewTool``, ``SOSensitivity``, ``ProjectSensitivity`` ...), so files written with the
older root ``<BioScoutDocument Version="1|2">`` are still read."""
import xml.etree.ElementTree as ET

ROOT = "BioScout"
OLD_ROOTS = ("BioScoutDocument",)


def version():
    try:
        from bioscout import __version__
        return str(__version__)
    except Exception:                                            # noqa: BLE001
        return "unknown"


def new_root():
    """-> ET.Element('BioScout', Version='<bioscout version>')."""
    return ET.Element(ROOT, Version=version())
