"""
Ticket numbers used to be "the last number plus one", so two tickets raised in
the same moment, or one raised after the newest was deleted, could share a
number. The older ticket keeps it; the others get a new one. The next
migration makes the database refuse a shared number.
"""
from django.db import migrations
from django.db.models import Count, Max


def give_each_ticket_its_own_number(apps, schema_editor):
    Ticket = apps.get_model('vats', 'Ticket')
    shared = (Ticket.objects.exclude(number=None).values('number')
              .annotate(n=Count('id')).filter(n__gt=1).values_list('number', flat=True))
    for number in list(shared):
        for ticket in Ticket.objects.filter(number=number).order_by('id')[1:]:
            top = (Ticket.objects.aggregate(top=Max('number'))['top'] or '')[3:]
            highest_id = Ticket.objects.aggregate(top=Max('id'))['top']
            ticket.number = f'TKT{max(highest_id, int(top) if top.isdigit() else 0) + 1:06d}'
            ticket.save(update_fields=['number'])


class Migration(migrations.Migration):

    dependencies = [('vats', '0007_priorities_p1_to_p4')]

    operations = [migrations.RunPython(give_each_ticket_its_own_number, migrations.RunPython.noop)]
