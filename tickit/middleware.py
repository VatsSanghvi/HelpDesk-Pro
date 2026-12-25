"""What the browser is told about every page of the site."""
from django.conf import settings


def security_headers(get_response):
    """Adds SECURITY_HEADERS to every page, except Django's own debug pages, which need their scripts."""
    def middleware(request):
        response = get_response(request)
        if not (settings.DEBUG and response.status_code in (404, 500)):
            for name, value in settings.SECURITY_HEADERS.items():
                response.headers.setdefault(name, value)
        return response
    return middleware
