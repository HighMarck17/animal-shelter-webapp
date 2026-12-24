"""
Contacts app serializers - Contact messages serialization
"""
from rest_framework import serializers # pyright: ignore[reportMissingImports]
from .models import ContactMessage
from .validators import check_email, check_message
from apps.dogs.models import Dog


class ContactMessageSerializer(serializers.ModelSerializer):
    """Serializer for contact messages."""
    # Same dogs as the form: the browsable API lists the choices to anyone
    dog = serializers.PrimaryKeyRelatedField(
        queryset=Dog.objects.available(),
        pk_field=serializers.IntegerField(),
        required=False,
        allow_null=True,
        label='Cane di interesse',
        error_messages={'does_not_exist': "Il cane selezionato non è disponibile per l'adozione."},
    )
    dog_name = serializers.CharField(source='dog.name', read_only=True, allow_null=True)
    subject_display = serializers.CharField(source='get_subject_display', read_only=True)
    
    class Meta:
        model = ContactMessage
        fields = [
            'id', 'name', 'email', 'phone', 'subject', 'subject_display',
            'dog', 'dog_name', 'message', 'created_at'
        ]
        read_only_fields = ['created_at']
    
    def validate_message(self, value):
        return check_message(value)

    def validate_email(self, value):
        return check_email(value)

    def create(self, validated_data):
        """Create a new message."""
        return ContactMessage.objects.create(**validated_data)
