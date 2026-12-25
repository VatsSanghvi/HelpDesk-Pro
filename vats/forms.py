from datetime import date
from zoneinfo import available_timezones

from django import forms
from django.conf import settings
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from registration.models import User
from . import attachments
from .company import clock
from .holidays import PROVINCES
from .models import Ticket, Category, Company, Subcategory, Detail, Customer, SlaPolicy


def _person_label(user):
    """People are chosen by name; the model's own label is the email address."""
    return user.get_full_name() or user.email


def _name_choices(form):
    """Readable placeholders and labels for the priority and people dropdowns."""
    if 'priority' in form.fields:
        form.fields['priority'].choices = [('', 'Choose a priority')] + list(Ticket.priority_choice)
        form.fields['priority'].error_messages['required'] = 'Choose a priority.'
    if 'assigned_to' in form.fields:
        form.fields['assigned_to'].queryset = User.objects.managers()
        form.fields['assigned_to'].empty_label = 'Choose a manager'
        form.fields['assigned_to'].label_from_instance = _person_label
        form.fields['assigned_to'].error_messages['required'] = 'Choose a manager.'
    if 'created_by' in form.fields:
        form.fields['created_by'].label_from_instance = _person_label

def _optional_sla_fields(form):
    """Product and service are optional; they only steer which SLA policy applies."""
    for name in ('product', 'service'):
        if name in form.fields:
            form.fields[name].required = False
            form.fields[name].empty_label = 'None'


def level_errors(category, subcategory, detail):
    """
    The category's levels must belong together. The dropdowns only offer ones
    that do, but anything can be posted. Returns {field: message}.
    """
    errors = {}
    if category and subcategory and subcategory.category_id != category.pk:
        errors['subcategory'] = 'This subcategory is not under that category.'
    if detail and (not subcategory or detail.subcategory_id != subcategory.pk):
        errors['detail'] = 'This detail is not under that subcategory.'
    return errors


class FilesInput(forms.FileInput):
    allow_multiple_selected = True


class FilesField(forms.FileField):
    """Files to add to a ticket, checked by vats/attachments.py. The browser checks the same before sending."""
    widget = FilesInput

    def __init__(self, **kwargs):
        super().__init__(
            required=False, label='Files',
            help_text=f'Pictures, PDF, Office and text files, up to {settings.ATTACHMENT_MAX_MB} MB each.', **kwargs)

    def widget_attrs(self, widget):
        return {**super().widget_attrs(widget), 'accept': ','.join(f'.{kind}' for kind in attachments.KINDS),
                'data-max-files': attachments.MAX_FILES, 'data-max-mb': settings.ATTACHMENT_MAX_MB}

    def clean(self, files, initial=None):
        reasons = attachments.refusals(files or [])
        if reasons:
            raise forms.ValidationError(reasons)
        return files or []


class LevelsMixin:
    """For the ticket forms that ask for a category, a subcategory and a detail."""

    def clean(self):
        data = super().clean()
        for field, message in level_errors(data.get('category'), data.get('subcategory'), data.get('detail')).items():
            self.add_error(field, message)
        return data


class TicketForm(LevelsMixin, forms.ModelForm):

    files = FilesField()

    class Meta:
        model = Ticket
        fields = ("category", "subcategory", "detail", "product", "service", "title","problem_descp")
        labels = {'problem_descp': 'Problem description'}
        
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _optional_sla_fields(self)
        # Optional in the database (emailed tickets), required on the form.
        self.fields['category'].required = True
        self.fields['subcategory'].required = True
        self.fields['detail'].required = False
        self.fields['detail'].empty_label = 'None'
        self.fields['category'].empty_label = 'Choose a category'
        self.fields['subcategory'].empty_label = 'Choose a subcategory'
        self.fields['category'].error_messages['required'] = 'Choose a category.'
        self.fields['subcategory'].error_messages['required'] = 'Choose a subcategory.'
        self.fields['title'].error_messages['required'] = 'Give the ticket a short title.'
        self.fields['problem_descp'].error_messages['required'] = 'Describe the problem so IT can act on it.'

class NoteForm(forms.Form):
    """A note on a ticket: words, files or both."""
    work_note = forms.CharField(label='Add a work note', required=False, widget=forms.Textarea(attrs={
        'rows': 3, 'placeholder': 'Add a note, comment, or update about this ticket'}))
    files = FilesField()
    only_it = forms.BooleanField(label='Only IT can see this', required=False)

    def clean(self):
        data = super().clean()
        if not data.get('work_note') and not data.get('files') and 'files' not in self.errors:
            self.add_error('work_note', 'Write a note or add a file first.')
        return data


class TicketApproveForm(LevelsMixin, forms.ModelForm):

    class Meta:
        model = Ticket
        fields = ("category", "subcategory", "detail", "product", "service", "priority", "assigned_to")
        help_texts = {'detail': ''}
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _optional_sla_fields(self)
        # Triage is where an emailed ticket gets its category, and where a
        # wrong one can be corrected.
        self.fields['category'].required = True
        self.fields['subcategory'].required = True
        self.fields['category'].empty_label = 'Choose a category'
        self.fields['subcategory'].empty_label = 'Choose a subcategory'
        self.fields['detail'].required = False
        self.fields['detail'].empty_label = 'None'
        self.fields['category'].error_messages['required'] = 'Choose a category.'
        self.fields['subcategory'].error_messages['required'] = 'Choose a subcategory.'
        self.fields['priority'].required = True
        self.fields['assigned_to'].required = True
        _name_choices(self)

class TicketUpdateForm(forms.ModelForm):
    
    class Meta:
        model = Ticket
        fields = ("category","subcategory", "detail", "title","problem_descp","created_by","status","assigned_to","priority")
        labels = {'problem_descp': 'Problem description', 'created_by': 'Raised by', 'assigned_to': 'Assigned to'}
        help_texts = {'detail': ''}
    
    def __init__(self, *args, **kwargs):
        super(TicketUpdateForm,self).__init__(*args, **kwargs)
        self.fields['category'].disabled = True
        self.fields['subcategory'].disabled = True
        self.fields['detail'].disabled = True
        self.fields['title'].disabled = True
        self.fields['problem_descp'].disabled = True
        self.fields['created_by'].disabled = True
        self.fields['status'].disabled = True
        self.fields['assigned_to'].required = True
        self.fields['priority'].required = True
        _name_choices(self)

class CategoryForm(forms.ModelForm):
    
    class Meta:
        model = Category
        fields = ("name",)
        
class SubcategoryForm(forms.ModelForm):
    
    class Meta:
        model = Subcategory
        fields = ("category", "name")


class TicketTransferForm(forms.Form):
    assigned_to = forms.ModelChoiceField(
        label="Transfer to", queryset=User.objects.none(), empty_label="Choose a manager",
        error_messages={'required': 'Choose who takes the ticket.'},
    )
    reason = forms.CharField(
        label="Reason (optional)", required=False, max_length=300,
        widget=forms.Textarea(attrs={'rows': 3}),
    )

    def __init__(self, *args, ticket=None, **kwargs):
        super().__init__(*args, **kwargs)
        managers = User.objects.managers()
        if ticket and ticket.assigned_to_id:
            managers = managers.exclude(pk=ticket.assigned_to_id)
        self.fields['assigned_to'].queryset = managers
        self.fields['assigned_to'].label_from_instance = _person_label


class DetailForm(forms.ModelForm):

    class Meta:
        model = Detail
        fields = ("name",)


class NamedItemForm(forms.ModelForm):
    """Customers, products and services: just a name."""

    class Meta:
        fields = ("name",)

    @classmethod
    def for_model(cls, model):
        return forms.modelform_factory(model, form=cls, fields=("name",))


class CustomerForm(forms.ModelForm):
    """A customer and the contacts (users) who belong to it."""

    contacts = forms.ModelMultipleChoiceField(
        queryset=User.objects.order_by('first_name', 'last_name'), required=False,
        widget=forms.SelectMultiple(attrs={'size': 10}),
        help_text="People who raise tickets for this customer. A person belongs to one customer at most, "
                  "so adding them here moves them from any other.",
    )

    class Meta:
        model = Customer
        fields = ("name",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['contacts'].label_from_instance = lambda u: f"{_person_label(u)} ({u.email})"
        if self.instance.pk:
            self.fields['contacts'].initial = list(self.instance.contacts.values_list('pk', flat=True))

    def save(self, commit=True):
        customer = super().save(commit=commit)
        if commit:
            chosen = self.cleaned_data['contacts']
            customer.contacts.exclude(pk__in=[u.pk for u in chosen]).update(customer=None)
            User.objects.filter(pk__in=[u.pk for u in chosen]).update(customer=customer)
        return customer


class SlaPolicyForm(forms.ModelForm):

    class Meta:
        model = SlaPolicy
        fields = (
            "name", "is_active", "customer", "product", "service", "contact",
            "p1_response_hours", "p1_resolution_hours",
            "p2_response_hours", "p2_resolution_hours",
            "p3_response_hours", "p3_resolution_hours",
            "p4_response_hours", "p4_resolution_hours",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in SlaPolicy.CONDITIONS:
            self.fields[name].empty_label = 'Any'
        self.fields['contact'].label_from_instance = lambda u: f"{_person_label(u)} ({u.email})"
        self.fields['contact'].queryset = User.objects.order_by('first_name', 'last_name')

    def clean(self):
        data = super().clean()
        if data.get('is_active'):
            same = SlaPolicy.objects.filter(is_active=True)
            for name in SlaPolicy.CONDITIONS:
                value = data.get(name)
                same = same.filter(**{name: value}) if value else same.filter(**{f"{name}__isnull": True})
            if self.instance.pk:
                same = same.exclude(pk=self.instance.pk)
            clash = same.first()
            if clash:
                raise forms.ValidationError(
                    f'The active policy "{clash.name}" already covers exactly these conditions. '
                    'Change the conditions, or switch one of the two off.'
                )
        for level in ('p1', 'p2', 'p3', 'p4'):
            response = data.get(f'{level}_response_hours')
            resolution = data.get(f'{level}_resolution_hours')
            if response is not None and resolution is not None and response > resolution:
                self.add_error(f'{level}_response_hours', 'The response target should not be longer than the resolution target.')
        return data


HALF_HOURS = [(minutes, clock(minutes)) for minutes in range(0, 24 * 60 + 1, 30)]
CANADA = [
    ('America/St_Johns', 'Newfoundland'), ('America/Halifax', 'Atlantic'), ('America/Toronto', 'Eastern'),
    ('America/Winnipeg', 'Central'), ('America/Regina', 'Saskatchewan'), ('America/Edmonton', 'Mountain'),
    ('America/Vancouver', 'Pacific'), ('America/Whitehorse', 'Yukon'),
]


def time_zones():
    """Canada first, then the rest of the world by the name computers use."""
    canada = [(zone, f"{name} ({zone.split('/')[1].replace('_', ' ')})") for zone, name in CANADA]
    others = sorted(zone for zone in available_timezones() - dict(CANADA).keys() if '/' in zone and not zone.startswith('Etc/'))
    return [('Canada', canada), ('Elsewhere', [(zone, zone.replace('_', ' ')) for zone in others])]


class CompanyForm(forms.ModelForm):
    """The settings page. Everything here takes effect at once."""

    LOGOS = ('png', 'jpg', 'jpeg', 'webp')

    remove_logo = forms.BooleanField(label='Remove the logo', required=False)
    opens = forms.TypedChoiceField(label='Opens at', choices=HALF_HOURS[:-1], coerce=int)
    closes = forms.TypedChoiceField(label='Closes at', choices=HALF_HOURS[1:], coerce=int)
    work_days = forms.MultipleChoiceField(
        label='Working days', choices=[(str(number), day) for number, day in enumerate(Company.DAYS)],
        widget=forms.CheckboxSelectMultiple, error_messages={'required': 'Choose at least one working day.'})
    province = forms.ChoiceField(
        label='Public holidays', choices=[('', 'None')] + list(PROVINCES.items()), required=False,
        help_text='Deadlines skip the public holidays of this province, every year.')
    time_zone = forms.ChoiceField(label='Time zone', choices=time_zones)

    class Meta:
        model = Company
        fields = ('name', 'logo', 'opens', 'closes', 'work_days', 'working_hours_only', 'deadline_warnings', 'time_zone',
                  'province', 'days_off')
        labels = {'working_hours_only': 'Deadlines count only these hours', 'days_off': 'Other days off',
                  'deadline_warnings': 'Warn IT about deadlines'}
        help_texts = {
            'name': 'Shown on every page and in every email.',
            'logo': 'PNG, JPG or WebP, up to 1 MB. It is shown on white.',
            'working_hours_only': 'When this is off, deadlines run day and night.',
            'deadline_warnings': 'The manager gets an email when a quarter of the time is left. When it has run out, Admins get one too.',
            'days_off': 'One on each line: the date, then what it is.',
        }
        widgets = {
            'logo': forms.FileInput(attrs={'accept': '.png,.jpg,.jpeg,.webp'}),
            'days_off': forms.Textarea(attrs={'rows': 4, 'placeholder': '2027-12-27 Office closed'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial['work_days'] = list(self.instance.work_days)

    def clean_name(self):
        return ' '.join(self.cleaned_data['name'].split())      # one line: it goes in the header of every email

    def clean_logo(self):
        logo = self.cleaned_data['logo']
        if isinstance(logo, UploadedFile):                      # otherwise it is the one already there
            if attachments.ending(logo.name) not in self.LOGOS:
                raise forms.ValidationError('Use a PNG, JPG or WebP picture.')
            if logo.size > attachments.MB:
                raise forms.ValidationError('The logo can be up to 1 MB.')
            if attachments.refusal(logo):
                raise forms.ValidationError(attachments.refusal(logo))
        return logo

    def clean_work_days(self):
        return ''.join(sorted(self.cleaned_data['work_days']))

    def clean_days_off(self):
        days = {}
        for number, line in enumerate(self.cleaned_data['days_off'].splitlines(), 1):
            day, _, name = line.strip().partition(' ')
            if day:
                try:
                    days[date.fromisoformat(day)] = ' '.join(name.split())
                except ValueError:
                    raise forms.ValidationError(f'Line {number} needs a date first, such as 2027-12-27.')
        return '\n'.join(f'{day} {name}'.strip() for day, name in sorted(days.items()))

    def clean(self):
        data = super().clean()
        if data.get('opens') is not None and data.get('closes') is not None and data['closes'] <= data['opens']:
            self.add_error('closes', 'Closing time must be after opening time.')
        if data.get('remove_logo') and not isinstance(data.get('logo'), UploadedFile):
            data['logo'] = False                                # Django's way to say: empty it
        return data

    def save(self, person):
        before = Company.objects.values_list('logo', flat=True).first()
        company = super().save(commit=False)
        company.changed_by = person
        company.save()
        if before and before != company.logo.name:
            transaction.on_commit(lambda: default_storage.delete(before))
        return company
