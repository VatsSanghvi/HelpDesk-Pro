from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.shortcuts import render
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.utils.html import format_html
from django.utils.http import urlencode
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from vats.dashboard import build_dashboard
from vats.models import Ticket

from .decorators import admin_required, my_user_details, refuse
from .forms import AccountForm, CustomUserCreationForm, NameForm
from .models import User


@login_required
def home(request):
    return render(request, 'registration/home.html', build_dashboard(request.user))


def admin_sign_in(request):
    """Django's admin sends people here to sign in; they do that on the site's own page."""
    if request.user.is_authenticated and not request.user.is_staff:
        return refuse(request)
    return redirect_to_login(request.GET.get('next') or reverse('admin:index'))


@method_decorator(admin_required, name='dispatch')
class UserListView(ListView):
    """Everyone, or everyone with one role. People who have left come last."""
    model = User
    ordering = ('-is_active', 'first_name', 'last_name')

    def get_queryset(self):
        people = super().get_queryset()
        return people.filter(role=self.kwargs['role']) if 'role' in self.kwargs else people

    def get_context_data(self, **kwargs):
        return super().get_context_data(role=self.kwargs.get('role'), **kwargs)


@method_decorator(my_user_details, name='dispatch')
class UserDetailView(DetailView):
    model = User
    context_object_name = 'user_details'


@method_decorator(admin_required, name='dispatch')
class UserCreateView(CreateView):
    form_class = CustomUserCreationForm
    template_name = 'registration/user_form.html'


@method_decorator(my_user_details, name='dispatch')
class UserUpdateView(UpdateView):
    """An Admin runs the whole account. Everyone else can only correct their own name."""
    model = User
    template_name = 'registration/user_form.html'

    def get_form_class(self):
        return AccountForm if self.request.user.role == 'Admin' else NameForm

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), 'editor': self.request.user}

    def form_valid(self, form):
        response = super().form_valid(form)
        person = self.object
        messages.success(self.request, f'{person.get_full_name()} saved.')
        left = 0 if person.is_active and person.role == 'Manager' else Ticket.objects.filter(assigned_to=person).open().count()
        if left:
            messages.warning(self.request, format_html(
                '{} still has {} open ticket{}. <a href="{}?{}">Give them to someone else</a>.',
                person.get_full_name(), left, '' if left == 1 else 's', reverse('ticket_list'), urlencode({'q': person.get_full_name()})))
        return response
