"""
Role checks for the web views.

Every check here sends a signed-out visitor to the login page first, so the
order in which a view stacks these decorators with login_required can never
turn a missing session into a server error (and a debug page).
"""
from functools import wraps

from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.shortcuts import get_object_or_404, redirect

from vats.models import Ticket


def _refuse(request):
    messages.warning(request, 'You are not allowed to access this page.')
    return redirect('home')


def _role_check(allowed):
    """Build a decorator that lets the request through only when allowed(request, kwargs) is true."""
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if allowed(request, kwargs):
                return view(request, *args, **kwargs)
            return _refuse(request)
        return wrapper
    return decorator


def logout_required(my_function):
    @wraps(my_function)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return my_function(request, *args, **kwargs)
        return redirect('/')
    return wrapper


admin_required   = _role_check(lambda request, kw: request.user.role == "Admin")
manager_required = _role_check(lambda request, kw: request.user.role == "Manager")
viewer_required  = _role_check(lambda request, kw: request.user.role == "Viewer")

viewer_required_only = _role_check(
    lambda request, kw: request.user.role == "Viewer" and request.user.id == kw.get('id')
)


def _ticket(kw):
    return get_object_or_404(Ticket, id=kw['id'])


# Admin, or the Manager the ticket is assigned to.
viewernotallowed = _role_check(
    lambda request, kw: request.user.role == "Admin"
    or (request.user.role == "Manager" and _ticket(kw).assigned_to_id == request.user.id)
)

# The Viewer who raised the ticket, or the Manager it is assigned to.
adminnotallowed = _role_check(
    lambda request, kw: (
        (request.user.role == "Viewer" and _ticket(kw).created_by_id == request.user.id)
        or (request.user.role == "Manager" and _ticket(kw).assigned_to_id == request.user.id)
    )
)

# Only the Manager the ticket is assigned to.
assigned_manager_required = _role_check(
    lambda request, kw: request.user.role == "Manager" and _ticket(kw).assigned_to_id == request.user.id
)

# An Admin, or the person themselves.
my_user_details = _role_check(
    lambda request, kw: request.user.role == "Admin" or request.user.id == kw.get('pk')
)
