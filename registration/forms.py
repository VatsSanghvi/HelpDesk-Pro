from django.contrib.auth.forms import UserCreationForm, UserChangeForm
from .models import User

class CustomUserCreationForm(UserCreationForm):

    class Meta:
        model = User
        fields = ('email', 'first_name', 'last_name', 'phone_number','role', 'customer')
        labels = {'email': 'Email address', 'first_name': 'First name', 'last_name': 'Last name', 'phone_number': 'Phone number'}
        help_texts = {'customer': 'Optional. Decides which SLA policy this person\'s tickets get.'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # A readable placeholder instead of Django's row of dashes.
        self.fields['role'].choices = [('', 'Choose a role')] + list(User.role_choice)
        self.fields['customer'].empty_label = 'None'

class CustomUserChangeForm(UserChangeForm):

    class Meta:
        model = User
        fields = ('email', 'first_name', 'last_name')
        labels = {'email': 'Email address', 'first_name': 'First name', 'last_name': 'Last name'}