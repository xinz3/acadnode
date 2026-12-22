"""Private, non-secret preferences. Environment overrides the local JSON file."""
import json
import os
from pathlib import Path

HOME = Path.home()
STATE = HOME / 'Library' / 'Application Support' / 'AcadNode'
CONFIG = Path(os.environ.get('ACADNODE_CONFIG') or STATE / 'settings.json').expanduser()
try:
    _prefs = json.loads(CONFIG.read_text(encoding='utf-8'))
except FileNotFoundError:
    if os.environ.get('ACADNODE_CONFIG'):
        raise
    _prefs = {}


def setting(key, default=''):
    return os.environ.get('ACADNODE_' + key.upper()) or _prefs.get(key) or default


def location(key, default):
    path = Path(setting(key, default)).expanduser()
    if not path.is_absolute() or path == Path(path.anchor) or path == HOME:
        raise ValueError('Choose a dedicated absolute path for ' + key)
    return path


DB = location('db', STATE / 'records' / 'academic.sqlite3')
SCHOOL = location('school', STATE / 'school')
INBOX = location('inbox', SCHOOL / 'acadnode-inbox')
HEALTH = location('health', STATE / 'privacy-health.sh')
PDFTOTEXT = setting('pdftotext', 'pdftotext')


def matches(label, day, cents):
    """Only apply optional labels to a configured ISO date and amount in cents."""
    return cents > 0 and setting(label) == f'{day}:{cents}'
