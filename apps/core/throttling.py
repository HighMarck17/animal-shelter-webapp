"""
API throttles keyed on the real client IP. DRF would otherwise identify clients
by X-Forwarded-For, which they can set themselves (see apps/core/client_ip.py).
"""
from rest_framework.throttling import AnonRateThrottle

from apps.core.client_ip import get_client_ip


class ClientIpAnonRateThrottle(AnonRateThrottle):

    def get_ident(self, request):
        return get_client_ip(request)


class ContactRateThrottle(ClientIpAnonRateThrottle):
    """Same limit as the contact form."""
    scope = 'contact'
