"""
The Power BI report, checked without Power BI: its files must agree with each
other and with the feed. When they do not, a client sees an empty chart, or a
report that will not open.

Run with:  python manage.py test
"""
import json
import re
from pathlib import Path
from unittest import skipUnless

from django.conf import settings
from django.test import override_settings

from vats.tests import Fixture

FILES = Path(settings.BASE_DIR) / 'powerbi'


def named(kind, text):
    """The names of the measures or columns in one table's file."""
    found = re.findall(rf"^\t{kind} (?:'((?:[^']|'')+)'|([^\s=]+))", text, re.MULTILINE)
    return [quoted.replace("''", "'") or plain for quoted, plain in found]


def fields(node, tables=None):
    """Every (kind, table, name) a page asks for, however deep it sits in the file."""
    if isinstance(node, list):
        for item in node:
            yield from fields(item, tables)
    elif isinstance(node, dict):
        if isinstance(node.get('From'), list):          # a filter gives its tables short names
            tables = {source['Name']: source.get('Entity') for source in node['From']}
        for kind in ('Column', 'Measure'):
            field = node.get(kind)
            if isinstance(field, dict) and 'Property' in field:
                source = field['Expression'].get('SourceRef', {})
                yield kind.lower(), source.get('Entity') or (tables or {}).get(source.get('Source')), field['Property']
        for value in node.values():
            yield from fields(value, tables)


@skipUnless(FILES.exists(), 'This copy comes without the Power BI report.')
class PowerBiReportTests(Fixture):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.model = {path.stem: path.read_text(encoding='utf-8')
                     for path in FILES.glob('*.SemanticModel/definition/tables/*.tmdl')}
        cls.columns = {table: named('column', text) for table, text in cls.model.items()}
        cls.measures = {table: named('measure', text) for table, text in cls.model.items()}
        cls.pages = {path: json.loads(path.read_text(encoding='utf-8'))
                     for path in FILES.glob('*.Report/definition/pages/**/*.json')}

    def test_no_two_fields_share_a_name(self):
        """Power BI refuses to open a report where a column and a measure of one table do."""
        measures = [name.lower() for names in self.measures.values() for name in names]
        self.assertEqual(len(measures), len(set(measures)))
        for table, names in self.columns.items():
            names = [name.lower() for name in names]
            self.assertEqual(len(names), len(set(names)), table)
            self.assertEqual(set(names) & set(measures), set(), table)

    def test_every_field_on_the_pages_exists(self):
        known = {('column', table, name) for table, names in self.columns.items() for name in names}
        known |= {('measure', table, name) for table, names in self.measures.items() for name in names}
        asked = {field: path.parent.name for path, page in self.pages.items() for field in fields(page)}
        self.assertGreater(len(asked), 50)
        self.assertEqual({field: place for field, place in asked.items() if field not in known}, {})

    def test_every_button_leads_to_a_page(self):
        pages = {page['name'] for path, page in self.pages.items() if path.name == 'page.json'}
        targets = re.findall(r'"navigationSection": \{"expr": \{"Literal": \{"Value": "\'([^\']+)\'"',
                             ' '.join(json.dumps(page) for page in self.pages.values()))
        self.assertGreater(len(targets), 0)
        self.assertEqual(set(targets) - pages, set())

    @override_settings(POWERBI_API_KEY='the-report-key')
    def test_the_website_sends_every_field_the_report_reads(self):
        self.ticket('Printer jam')
        sent = self.client.get('/api/v1/powerbi/tickets/?key=the-report-key').json()[0]
        read = re.findall(r'"(\w+)"', re.search(r'Fields = \{(.*?)\}', self.model['Tickets'], re.DOTALL).group(1))
        self.assertGreater(len(read), 10)
        self.assertEqual(set(read) - set(sent), set())
