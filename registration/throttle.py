"""
A limit on sign-in and password-reset attempts.

Without one, anyone can try passwords against an account for as long as they
like, or fill someone's inbox with reset emails. Attempts are counted in the
cache per email address and per client IP; past LOGIN_MAX_ATTEMPTS in
LOGIN_LOCKOUT_MINUTES, further tries are refused until the window passes.
A successful sign-in clears the count for that address.
"""
from django.conf import settings
from django.contrib.auth import views as auth_views
from django.core.cache import cache

from .forms import ResetForm


def _limit():
    return getattr(settings, 'LOGIN_MAX_ATTEMPTS', 5)


def _window():
    return getattr(settings, 'LOGIN_LOCKOUT_MINUTES', 15) * 60


def _keys(request, prefix, address):
    ip = request.META.get('REMOTE_ADDR', '')
    keys = [f'throttle:{prefix}:ip:{ip}']
    if address:
        keys.append(f'throttle:{prefix}:addr:{address.strip().lower()}')
    return keys


def is_locked(request, prefix, address):
    return any(cache.get(key, 0) >= _limit() for key in _keys(request, prefix, address))


def record_attempt(request, prefix, address):
    for key in _keys(request, prefix, address):
        cache.add(key, 0, _window())
        try:
            cache.incr(key)
        except ValueError:          # expired between add and incr
            cache.set(key, 1, _window())


def clear(request, prefix, address):
    cache.delete_many(_keys(request, prefix, address)[1:])


LOCKED_MESSAGE = 'Too many attempts. Wait {minutes} minutes, then try again.'


class ThrottledLoginView(auth_views.LoginView):
    def post(self, request, *args, **kwargs):
        address = request.POST.get('username', '')
        if is_locked(request, 'login', address):
            return self.render_to_response(
                self.get_context_data(locked=LOCKED_MESSAGE.format(minutes=_window() // 60)), status=429)
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        record_attempt(self.request, 'login', self.request.POST.get('username', ''))
        return super().form_invalid(form)

    def form_valid(self, form):
        clear(self.request, 'login', self.request.POST.get('username', ''))
        return super().form_valid(form)


class ThrottledPasswordResetView(auth_views.PasswordResetView):
    form_class = ResetForm
    subject_template_name = 'emails/password_reset_subject.txt'
    email_template_name = 'emails/password_reset.txt'
    html_email_template_name = 'emails/password_reset.html'

    def post(self, request, *args, **kwargs):
        address = request.POST.get('email', '')
        if is_locked(request, 'reset', address):
            return self.render_to_response(
                self.get_context_data(locked=LOCKED_MESSAGE.format(minutes=_window() // 60)), status=429)
        record_attempt(request, 'reset', address)
        return super().post(request, *args, **kwargs)
