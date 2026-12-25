from . import company_views, views, sla_views
from django.urls import path

urlpatterns = [
    path('settings/', company_views.company_settings, name='company_settings'),
    path('logo/', company_views.company_logo, name='company_logo'),

    path('ticket_create/', views.ticket_create, name='ticket_create'),
    path('ticket_list/', views.ticket_list, name='ticket_list'),
    path('ticket_list/<str:status>', views.ticket_list_status, name='ticket_list_status'),
    path('ticket_update/<int:id>', views.ticket_update, name='ticket_update'),
    path('ticket_delete/<int:id>', views.ticket_delete, name='ticket_delete'),
    path('ticket_detail/<int:id>', views.ticket_detail, name='ticket_detail'),

    path('ticket_approve/<int:id>', views.ticket_approve, name='ticket_approve'),
    path('ticket_scoping/<int:id>', views.ticket_scoping, name='ticket_scoping'),
    path('ticket_inprogress/<int:id>', views.ticket_inprogress, name='ticket_inprogress'),
    path('ticket_completed/<int:id>', views.ticket_completed, name='ticket_completed'),
    path('ticket_reject/<int:id>', views.ticket_reject, name='ticket_reject'),
    path('ticket_cancel/<int:id>', views.ticket_cancel, name='ticket_cancel'),
    path('ticket_rate/<int:id>', views.ticket_rate, name='ticket_rate'),
    path('ticket_bulk_action/', views.ticket_bulk_action, name='ticket_bulk_action'),
    path('my_tickets/', views.my_tickets, name='my_tickets'),
    path('attachment/<int:id>/', views.attachment_open, name='attachment_open'),
    path('attachment/<int:id>/remove/', views.attachment_remove, name='attachment_remove'),
    path('notification/<int:id>/', views.notification_open, name='notification_open'),
    path('notifications/read_all/', views.notifications_mark_all_read, name='notifications_mark_all_read'),

    # CATEGORY URLS
    path('category_create/', views.category_create, name='category_create'),
    path('category_list/', views.category_list, name='category_list'),
    path('category_delete/<int:id>', views.category_delete, name='category_delete'),

    # SUBCATEGORY URLS
    path('subcategory_create/<int:id>', views.subcategory_create, name='subcategory_create'),
    path('subcategory_list/<int:id>', views.subcategory_list, name='subcategory_list'),
    path('subcategory_delete/<int:id>', views.subcategory_delete, name='subcategory_delete'),
    
    # API
    path('ticket_transfer/<int:id>', views.ticket_transfer, name='ticket_transfer'),
    path('inbox/', views.inbound_list, name='inbound_list'),
    path('inbox/<int:id>', views.inbound_decide, name='inbound_decide'),
    path('detail_list/<int:id>', views.detail_list, name='detail_list'),
    path('detail_create/<int:id>', views.detail_create, name='detail_create'),
    path('detail_delete/<int:id>', views.detail_delete, name='detail_delete'),
    path('ajax/load-details/', views.load_details, name='ajax_load_details'),
    # SLA SETUP (Admin only)
    path('sla/policies/', sla_views.sla_policy_list, name='sla_policy_list'),
    path('sla/policies/new/', sla_views.sla_policy_edit, name='sla_policy_create'),
    path('sla/policies/<int:id>/', sla_views.sla_policy_edit, name='sla_policy_edit'),
    path('sla/policies/<int:id>/delete/', sla_views.sla_policy_delete, name='sla_policy_delete'),
    path('sla/<str:kind>/', sla_views.sla_item_list, name='sla_item_list'),
    path('sla/<str:kind>/new/', sla_views.sla_item_edit, name='sla_item_create'),
    path('sla/<str:kind>/<int:id>/', sla_views.sla_item_edit, name='sla_item_edit'),
    path('sla/<str:kind>/<int:id>/delete/', sla_views.sla_item_delete, name='sla_item_delete'),
    path('ajax/load-subcategories/', views.load_subcategories, name='ajax_load_subcategories'),
]