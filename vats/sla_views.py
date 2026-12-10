"""
Admin-only pages for SLA setup: policies, and the customers, products and
services that policies can target.
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from registration.decorators import admin_required

from .forms import CustomerForm, NamedItemForm, SlaPolicyForm
from .models import Customer, Product, Service, SlaPolicy

# url kind -> (model, singular, plural, what it is for)
KINDS = {
    'customers': (Customer, 'customer', 'Customers', 'Client organisations. Each contact (user) can belong to one.'),
    'products':  (Product,  'product',  'Products',  'What people raise tickets about. Picked on the ticket form and at triage.'),
    'services':  (Service,  'service',  'Services',  'The support service a ticket falls under. Picked on the ticket form and at triage.'),
}


def _kind(kind):
    if kind not in KINDS:
        raise Http404
    return KINDS[kind]


def _form_class(model):
    return CustomerForm if model is Customer else NamedItemForm.for_model(model)


@login_required
@admin_required
def sla_policy_list(request):
    policies = SlaPolicy.objects.select_related('customer', 'product', 'service', 'contact')
    return render(request, 'vats/sla_policy_list.html', {
        'policies': policies,
        'kinds': [(k, v[2]) for k, v in KINDS.items()],
    })


@login_required
@admin_required
def sla_policy_edit(request, id=None):
    policy = get_object_or_404(SlaPolicy, id=id) if id else None
    form = SlaPolicyForm(request.POST or None, instance=policy)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'SLA policy saved. It applies to tickets triaged from now on.')
        return redirect('sla_policy_list')
    return render(request, 'vats/sla_policy_form.html', {'form': form, 'policy': policy})


@login_required
@admin_required
@require_POST
def sla_policy_delete(request, id):
    policy = get_object_or_404(SlaPolicy, id=id)
    policy.delete()
    messages.success(request, 'SLA policy deleted. Tickets it already timed keep their deadlines.')
    return redirect('sla_policy_list')


@login_required
@admin_required
def sla_item_list(request, kind):
    model, singular, plural, about = _kind(kind)
    return render(request, 'vats/sla_item_list.html', {
        'items': model.objects.all(), 'kind': kind, 'singular': singular, 'plural': plural, 'about': about,
        'kinds': [(k, v[2]) for k, v in KINDS.items()],
    })


@login_required
@admin_required
def sla_item_edit(request, kind, id=None):
    model, singular, plural, about = _kind(kind)
    item = get_object_or_404(model, id=id) if id else None
    form = _form_class(model)(request.POST or None, instance=item)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, f'{singular.capitalize()} saved.')
        return redirect('sla_item_list', kind)
    return render(request, 'vats/sla_item_form.html', {
        'form': form, 'item': item, 'kind': kind, 'singular': singular, 'plural': plural,
    })


@login_required
@admin_required
@require_POST
def sla_item_delete(request, kind, id):
    model, singular, _, _ = _kind(kind)
    get_object_or_404(model, id=id).delete()
    messages.success(request, f'{singular.capitalize()} deleted.')
    return redirect('sla_item_list', kind)
