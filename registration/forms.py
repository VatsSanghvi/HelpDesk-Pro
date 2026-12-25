from django import forms
from django.contrib.auth.forms import PasswordResetForm, UserChangeForm, UserCreationForm

from .models import User


class PersonForm(forms.ModelForm):
    """What every form about a person has in common."""

    def __init__(self, *args, editor=None, **kwargs):
        self.editor = editor
        super().__init__(*args, **kwargs)
        # Words instead of Django's row of dashes.
        if 'role' in self.fields:
            self.fields['role'].choices = [('', 'Choose a role')] + list(User.role_choice)
            self.fields['role'].required = True
        if 'customer' in self.fields:
            self.fields['customer'].empty_label = 'None'

    def clean_email(self):
        """One account per address, whatever its capitals."""
        email = self.cleaned_data['email'].lower()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('Somebody already has an account with this email address.')
        return email


LABELS = {'email': 'Email address', 'first_name': 'First name', 'last_name': 'Last name',
          'phone_number': 'Phone number', 'is_active': 'Can sign in'}
HELP = {'customer': "Optional. Decides which SLA policy this person's tickets get.",
        'is_active': 'Turn this off when someone leaves. They are signed out at once and their tickets are kept.'}


class CustomUserCreationForm(PersonForm, UserCreationForm):
    class Meta:
        model = User
        fields = ('email', 'first_name', 'last_name', 'phone_number', 'role', 'customer')
        labels, help_texts = LABELS, HELP


class AccountForm(PersonForm):
    """Everything about an account, for an Admin."""

    class Meta:
        model = User
        fields = ('email', 'first_name', 'last_name', 'phone_number', 'role', 'customer', 'is_active')
        labels, help_texts = LABELS, HELP

    def clean(self):
        data = super().clean()
        if self.instance == self.editor and not (data.get('role') == 'Admin' and data.get('is_active')):
            raise forms.ValidationError('You cannot take away your own Admin access. Ask another Admin to do it.')
        return data


class NameForm(PersonForm):
    """What people can change about themselves."""

    class Meta:
        model = User
        fields = ('first_name', 'last_name')
        labels = LABELS


class CustomUserChangeForm(UserChangeForm):
    """Used by Django's own admin."""

    class Meta:
        model = User
        fields = ('email', 'first_name', 'last_name')
        labels = LABELS


class ResetForm(PasswordResetForm):
    """
    "Forgot password", also for people who never had one, such as someone whose
    first email was accepted as a ticket. Django would quietly send them nothing.
    """

    def get_users(self, email):
        return User.objects.filter(email__iexact=email, is_active=True)
