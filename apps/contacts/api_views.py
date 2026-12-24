"""
API Views for Contact app
"""
from rest_framework import mixins, status, viewsets # pyright: ignore[reportMissingImports]
from rest_framework.response import Response # pyright: ignore[reportMissingImports]
from apps.core.throttling import ContactRateThrottle

from .models import ContactMessage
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
        self.perform_create(serializer)

        return Response(
            {
                'message': 'Messaggio inviato con successo! Ti risponderemo al più presto.',
                'data': serializer.data
            },
            status=status.HTTP_201_CREATED
        )
