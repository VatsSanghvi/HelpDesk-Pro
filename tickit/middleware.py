"""What happens to every request before a page gets it, and what the browser is told about every page."""
from django.conf import settings
from django.shortcuts import render

from vats.attachments import MAX_FILES, MB


def security_headers(get_response):
    """Adds SECURITY_HEADERS to every page, except Django's own debug pages, which need their scripts."""
    def middleware(request):
        response = get_response(request)
        if not (settings.DEBUG and response.status_code in (404, 500)):
            for name, value in settings.SECURITY_HEADERS.items():
                response.headers.setdefault(name, value)
        return response
    return middleware


def request_size(get_response):
    """
    Refuses a request larger than every file a form takes together. Without
    this, Django would first write all of it to the disk, whatever its size.
    """
    def middleware(request):
        size = request.META.get('CONTENT_LENGTH') or ''
        if size.isdigit() and int(size) > (settings.ATTACHMENT_MAX_MB * MAX_FILES + 1) * MB:
            return render(request, '413.html', {'files': MAX_FILES, 'size': settings.ATTACHMENT_MAX_MB}, status=413)
        return get_response(request)
    return middleware
