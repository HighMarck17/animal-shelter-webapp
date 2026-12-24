"""
API Views for Contact app
"""
from rest_framework import mixins, status, viewsets # pyright: ignore[reportMissingImports]
from rest_framework.response import Response # pyright: ignore[reportMissingImports]
from apps.core.client_ip import get_client_ip
from apps.core.throttling import ContactRateThrottle

from .models import ContactMessage
from .notifications import send_notification_email
from .serializers import ContactMessageSerializer


class ContactMessageViewSet(mixins.CreateModelMixin, viewsets.GenericViewSet):
    """
    API ViewSet for contact messages. Staff read them in the admin.

    create: Send a new message
    """
    queryset = ContactMessage.objects.all()
    serializer_class = ContactMessageSerializer

    def get_throttles(self):
        throttles = super().get_throttles()
        if self.action == 'create':
            throttles.append(ContactRateThrottle())
        return throttles

    def create(self, request, *args, **kwargs):
        """Create a new message - public."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        message = serializer.save(
            ip_address=get_client_ip(request),
            user_agent=request.META.get('HTTP_USER_AGENT', '')[:500],
        )
        send_notification_email(request, message)

        return Response(
            {
                'message': 'Messaggio inviato con successo! Ti risponderemo al più presto.',
                'data': serializer.data
            },
            status=status.HTTP_201_CREATED
        )
