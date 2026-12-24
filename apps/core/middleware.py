"""
Custom middleware.
"""
import codecs
import time
import logging

from django.conf import settings # pyright: ignore[reportMissingModuleSource]
from django.http import HttpResponseBadRequest # pyright: ignore[reportMissingModuleSource]

from apps.core.client_ip import get_client_ip

logger = logging.getLogger(__name__)


class ResponseTimeMiddleware:
    """Middleware that measures the response time."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        start_time = time.time()

        response = self.get_response(request)

        duration = time.time() - start_time

        # Add a response-time header
        response['X-Response-Time'] = f"{duration:.3f}s"

        # Log slow requests (> 1 second)
        if duration > 1.0:
            logger.warning(
                f"Slow request: {request.method} {request.path} - {duration:.3f}s"
            )

        return response


class MalformedRequestMiddleware:
    """Stop input that no browser sends and that PostgreSQL refuses: without
    this every such request answered 500 and emailed the admins."""

    CHARSETS = ('utf-8', 'ascii', 'iso8859-1', 'cp1252')

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # The client chooses how its parameters are decoded
        if request.encoding and codecs.lookup(request.encoding).name not in self.CHARSETS:
            return HttpResponseBadRequest('Unsupported charset')

        if '\x00' in request.COOKIES.get(settings.SESSION_COOKIE_NAME, ''):
            del request.COOKIES[settings.SESSION_COOKIE_NAME]

        return self.get_response(request)


class RequestLoggingMiddleware:
    """Middleware that logs incoming requests."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Log the request
        logger.info(
            f"{request.method} {request.path} - "
            f"IP: {get_client_ip(request)}"
        )

        response = self.get_response(request)

        return response
