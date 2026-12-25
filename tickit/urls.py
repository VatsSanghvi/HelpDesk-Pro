"""Every address of the site: the pages people use, the REST API and Django's own admin."""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from registration.views import admin_sign_in

urlpatterns = [
    # Before admin.site.urls, so this one is used: there is only one page to
    # sign in on, and the limit on wrong passwords guards it.
    path('admin/login/', admin_sign_in),
    path('admin/', admin.site.urls),

    path('', include('registration.urls')),
    path('', include('vats.urls')),
    path('api/v1/', include('vats.api_urls')),
]

urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
