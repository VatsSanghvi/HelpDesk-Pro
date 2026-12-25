"""
A limit on sign-in and password-reset attempts.

Without one, anyone can try passwords against an account for as long as they
like, or fill someone's inbox with reset emails. Attempts are counted in the
cache for LOGIN_LOCKOUT_MINUTES: a few per email address (LOGIN_MAX_ATTEMPTS)
and many more per network address (LOGIN_MAX_ATTEMPTS_PER_IP). A successful
sign-in clears the count for that email address.
"""
from hashlib import sha256

from django.conf import settings
from django.contrib.auth import views as auth_views
from django.core.cache import cache

from vats.company import sender
from .forms import ResetForm


def _visitor(request):
    """The visitor's network address. Of the ones a proxy passes on only the last is its own; the rest can be made up."""
    if settings.BEHIND_HTTPS_PROXY:
        passed_on = request.META.get('HTTP_X_FORWARDED_FOR', '').split(',')[-1].strip()
        if passed_on:
            return passed_on
    return request.META.get('REMOTE_ADDR', '')


class Throttled:
    """A form view that refuses to answer once there were too many attempts."""
    counted = ''            # what the attempts are counted under
    email_field = ''        # the form field that says whose account it is

    def _email_key(self):
        email = self.request.POST.get(self.email_field, '').strip().lower()
        return f'attempts:{self.counted}:email:{sha256(email.encode()).hexdigest()}'

    def _limits(self):
        return {self._email_key(): settings.LOGIN_MAX_ATTEMPTS,
                f'attempts:{self.counted}:ip:{_visitor(self.request)}': settings.LOGIN_MAX_ATTEMPTS_PER_IP}

    def count_attempt(self):
        for key in self._limits():
            if not cache.add(key, 1, settings.LOGIN_LOCKOUT_MINUTES * 60):
                try:
                    cache.incr(key)
                except ValueError:          # it ran out between add and incr
                    cache.set(key, 1, settings.LOGIN_LOCKOUT_MINUTES * 60)

    def post(self, request, *args, **kwargs):
        if any(cache.get(key, 0) >= limit for key, limit in self._limits().items()):
            locked = f'Too many attempts. Wait {settings.LOGIN_LOCKOUT_MINUTES} minutes, then try again.'
            return self.render_to_response(self.get_context_data(locked=locked), status=429)
        return super().post(request, *args, **kwargs)


class ThrottledLoginView(Throttled, auth_views.LoginView):
    counted, email_field = 'login', 'username'

    def form_invalid(self, form):
        self.count_attempt()
        return super().form_invalid(form)

    def form_valid(self, form):
        cache.delete(self._email_key())
        return super().form_valid(form)


class ThrottledPasswordResetView(Throttled, auth_views.PasswordResetView):
    counted, email_field = 'reset', 'email'
    form_class = ResetForm
    subject_template_name = 'emails/password_reset_subject.txt'
    email_template_name = 'emails/password_reset.txt'
    html_email_template_name = 'emails/password_reset.html'

    @property
    def from_email(self):
        return sender()

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        if response.status_code != 429:
            self.count_attempt()
        return response
