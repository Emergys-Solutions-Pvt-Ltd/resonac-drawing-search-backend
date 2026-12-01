"""
Extract SAP document key fields from a repository file name.

SAP DMS extracts are usually named after the document info record key
(Document Number / Type / Part / Version), e.g.

    0000000000000010000234_DRW_000_00.dwg
    10000234-DRW-000-01.pdf
    10000234.tif

The patterns are tried in order; override them with the
``DRAWING_FILENAME_PATTERNS`` setting once real sample files are confirmed.
Each pattern may define the named groups ``number``, ``type``, ``part``
and ``version`` (only ``number`` is required).
"""
import os
import re
from dataclasses import dataclass

from django.conf import settings

DEFAULT_PATTERNS = [
    # NUMBER_TYPE_PART_VERSION  (DOKAR 1-3 chars, DOKTL 1-3 digits, DOKVR 1-2 chars)
    r'^(?P<number>[A-Za-z0-9.\-]+?)[_\s](?P<type>[A-Za-z0-9]{1,3})[_\s](?P<part>\d{1,3})[_\s](?P<version>[A-Za-z0-9]{1,2})$',
    r'^(?P<number>[A-Za-z0-9.]+?)-(?P<type>[A-Za-z]{1,3})-(?P<part>\d{1,3})-(?P<version>[A-Za-z0-9]{1,2})$',
    # NUMBER with a trailing revision, e.g. 10000234_Rev02 / 10000234 rev B
    r'^(?P<number>[A-Za-z0-9.\-]+?)[_\s\-]+rev\.?[_\s\-]*(?P<version>[A-Za-z0-9]{1,3})$',
    # Plain number
    r'^(?P<number>[A-Za-z0-9.\-_]+)$',
]


@dataclass
class ParsedName:
    number: str = ''
    type: str = ''
    part: str = ''
    version: str = ''


_compiled = None


def _patterns():
    global _compiled
    if _compiled is None:
        raw = getattr(settings, 'DRAWING_FILENAME_PATTERNS', None) or DEFAULT_PATTERNS
        _compiled = [re.compile(p, re.IGNORECASE) for p in raw]
    return _compiled


def reset_cache():
    global _compiled
    _compiled = None


def parse_file_name(file_name: str) -> ParsedName:
    stem = os.path.splitext(os.path.basename(file_name))[0].strip()
    for pattern in _patterns():
        match = pattern.match(stem)
        if match:
            groups = match.groupdict()
            return ParsedName(
                number=(groups.get('number') or '').strip(),
                type=(groups.get('type') or '').strip().upper(),
                part=(groups.get('part') or '').strip(),
                version=(groups.get('version') or '').strip().upper(),
            )
    return ParsedName(number=stem)
