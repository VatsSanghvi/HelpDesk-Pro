"""
The ticket export, one row definition for both CSV and Excel.

People type ticket titles, and a spreadsheet runs any text that starts like a
formula. Exported text is therefore always written as plain text.
"""
import io

import openpyxl
from django.utils import timezone
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill

HEADERS = [
    'Ticket #', 'Title', 'Category', 'Subcategory', 'Priority', 'Status', 'Customer',
    'Created By', 'Assigned To', 'Created At', 'Updated At', 'SLA Due By', 'Resolved At',
    'Resolution Time (hrs)', 'SLA Breached',
]
WIDTHS = [13, 44, 24, 24, 9, 13, 20, 20, 20, 17, 17, 17, 17, 21, 14]


def _local(moment):
    """A moment on the company's clock, without a zone, which is how a spreadsheet stores times."""
    return timezone.localtime(moment).replace(tzinfo=None, second=0, microsecond=0) if moment else None


def ticket_row(ticket):
    """One ticket in the order of HEADERS. Load the tickets with .with_names() first."""
    return [
        ticket.number, ticket.title, str(ticket.category or ''), str(ticket.subcategory or ''),
        ticket.priority or '', ticket.status or '', str(ticket.customer or ''),
        ticket.created_by.get_full_name(),
        ticket.assigned_to.get_full_name() if ticket.assigned_to else 'Unassigned',
        _local(ticket.created_at), _local(ticket.updated_at), _local(ticket.due_by), _local(ticket.resolved_at),
        ticket.resolution_time_hours, 'Yes' if ticket.is_late else 'No',
    ]


def csv_text(value):
    """A value as a CSV cell that a spreadsheet will show, not run."""
    if value is None:
        return ''
    if hasattr(value, 'strftime'):
        return value.strftime('%Y-%m-%d %H:%M')
    if isinstance(value, str) and value.startswith(('=', '+', '-', '@', '\t', '\r')):
        return "'" + value
    return value


def workbook(rows):
    """An .xlsx file of these rows, as bytes. Rows are streamed, so a long history stays light."""
    book = openpyxl.Workbook(write_only=True)
    sheet = book.create_sheet('Tickets')
    sheet.freeze_panes = 'C2'
    for column, width in enumerate(WIDTHS, start=1):
        sheet.column_dimensions[openpyxl.utils.get_column_letter(column)].width = width

    def cell(value, **style):
        text = isinstance(value, str)
        made = WriteOnlyCell(sheet, value=ILLEGAL_CHARACTERS_RE.sub('', value) if text else value)
        if text:
            made.data_type = 's'        # text, even when it starts with an equals sign
        elif hasattr(value, 'strftime'):
            made.number_format = 'yyyy-mm-dd hh:mm'
        for name, setting in style.items():
            setattr(made, name, setting)
        return made

    ink, white = PatternFill('solid', start_color='1C1F25', end_color='1C1F25'), Font(color='FFFFFF', bold=True)
    sheet.append([cell(header, fill=ink, font=white, alignment=Alignment(horizontal='left')) for header in HEADERS])
    for row in rows:
        sheet.append([cell(value) for value in row])
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()
