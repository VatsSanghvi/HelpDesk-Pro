"""
Files people add to a ticket: which ones are accepted, and what they are.

A file is somebody else's data, so nothing about it is taken on trust. Its
ending says what it is, its first bytes must agree, and the browser is told the
type from the table here, never the one the sender claimed. On the disk it has
a random name and no ending, so nothing there can be opened or run by mistake.

The forms and the support mailbox both ask here, so the answer is the same.
"""
import re
from math import ceil
from uuid import uuid4

from django.conf import settings
from django.utils import timezone

MAX_FILES = 5       # in one ticket form, note or email
MB = 1024 * 1024

_PICTURE = rb'\x89PNG\r\n\x1a\n|\xff\xd8\xff|GIF8[79]a|RIFF.{4}WEBP'
_OFFICE = rb'PK\x03\x04|\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'       # the second is one with a password
_TEXT = rb'\xff\xfe|\xfe\xff|[^\x00]+\Z'                         # programs hold zero bytes; so does UTF-16, which says so first
_OPEN_XML = 'application/vnd.openxmlformats-officedocument.'

# ending: (the type the browser is told, how such a file starts)
KINDS = {
    'png':  ('image/png', _PICTURE),
    'jpg':  ('image/jpeg', _PICTURE),
    'jpeg': ('image/jpeg', _PICTURE),
    'gif':  ('image/gif', _PICTURE),
    'webp': ('image/webp', _PICTURE),
    'heic': ('image/heic', rb'.{4}ftyp(heic|heix|hevc|mif1|msf1)'),
    'pdf':  ('application/pdf', rb'.{0,1000}%PDF-'),
    'docx': (_OPEN_XML + 'wordprocessingml.document', _OFFICE),
    'xlsx': (_OPEN_XML + 'spreadsheetml.sheet', _OFFICE),
    'pptx': (_OPEN_XML + 'presentationml.presentation', _OFFICE),
    'txt':  ('text/plain', _TEXT),
    'log':  ('text/plain', _TEXT),
    'csv':  ('text/plain', _TEXT),
}
# Sent with every file, so that not even a clever one can run as a page of this site.
INERT = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
# Every browser can draw these. The rest are downloaded.
PICTURES = ('png', 'jpg', 'jpeg', 'gif', 'webp')
IN_WORDS = 'picture, PDF, Word, Excel, PowerPoint or text file'


def ending(name):
    """'Photo.JPG' -> 'jpg'. Empty without one."""
    stem, _, last = name.rpartition('.')
    return last.lower() if stem else ''


def clean_name(name):
    """What the file was called and nothing else: no folders, no hidden characters, at most 100 characters."""
    name = (name or '').replace('\\', '/').rsplit('/', 1)[-1]
    name = ''.join(letter for letter in name if letter.isprintable()).strip() or 'file'
    last = ending(name)
    return name if len(name) <= 100 else f'{name[:99 - len(last)]}.{last}' if 0 < len(last) < 10 else name[:100]


def disk_name(attachment, filename):
    """Where the file goes, under MEDIA_ROOT."""
    return f'attachments/{timezone.now():%Y/%m}/{uuid4().hex}'


def content_type(name):
    """The type the browser is told, by the ending of an accepted file."""
    return KINDS[ending(name)][0]


def size_text(size):
    """1572864 -> '1.5 MB'. Whole kilobytes are rounded up, as Windows does."""
    return f'{size / MB:.1f}'.removesuffix('.0') + ' MB' if size >= MB else f'{ceil(size / 1024)} KB'


def refusal(file):
    """Why a file cannot be added, in a sentence for whoever sent it. Empty when it can."""
    name = clean_name(file.name)
    kind = KINDS.get(ending(name))
    if not kind:
        return f'{name} cannot be added. Send a {IN_WORDS}.'
    if not file.size:
        return f'{name} is empty.'
    if file.size > settings.ATTACHMENT_MAX_MB * MB:
        return f'{name} is {size_text(file.size)}. A file can be up to {settings.ATTACHMENT_MAX_MB} MB.'
    file.seek(0)
    start = file.read(2048)
    file.seek(0)
    if not re.match(kind[1], start, re.DOTALL):
        return f'{name} is not a real .{ending(name)} file, so it cannot be added.'
    return ''


def refusals(files):
    """Every reason why these files cannot be added together."""
    found = [reason for reason in map(refusal, files) if reason]
    if len(files) > MAX_FILES:
        found.insert(0, f'Add up to {MAX_FILES} files at a time.')
    return found


def names(files):
    """'error.png, log.txt', for the bell and the emails."""
    return ', '.join(clean_name(file.name) for file in files)
