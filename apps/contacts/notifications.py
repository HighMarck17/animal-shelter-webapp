"""
Email to the staff for every new message, from the form or the API.
"""
import logging

from django.conf import settings # pyright: ignore[reportMissingModuleSource]
from django.core.mail import send_mail # pyright: ignore[reportMissingModuleSource]
from django.utils import timezone # pyright: ignore[reportMissingModuleSource]

logger = logging.getLogger(__name__)


def send_notification_email(request, message):
    """Send a notification email to the staff when a new message arrives."""
    try:
        recipient_email = settings.STAFF_EMAIL
        subject = f'🐾 Nuovo messaggio da {message.name} - {message.get_subject_display()}'
        
        email_body = f"""
Nuovo messaggio ricevuto dal sito del {settings.SHELTER_NAME}!

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
👤 MITTENTE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Nome: {message.name}
Email: {message.email}
Telefono: {message.phone or 'Non fornito'}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📋 DETTAGLI RICHIESTA
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Oggetto: {message.get_subject_display()}
Cane di interesse: {message.dog.name if message.dog else 'Nessuno specifico'}
Data/Ora: {timezone.localtime(message.created_at).strftime('%d/%m/%Y alle %H:%M')}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
💬 MESSAGGIO
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{message.message}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🔍 INFO TECNICHE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
IP Address: {message.ip_address}
User Agent: {message.user_agent[:100]}
CAPTCHA Score: {message.spam_score}
ID Messaggio: #{message.id}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Rispondi direttamente a: {message.email}

Per visualizzare nel pannello admin:
{request.build_absolute_uri(f'/{settings.ADMIN_URL}contacts/contactmessage/{message.id}/change/')}

---
Questo messaggio è stato generato automaticamente dal sito {settings.SHELTER_NAME}.
        """
        
        send_mail(
            subject=' '.join(subject.split()),  # a line break in the name would stop the email
            message=email_body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[recipient_email],
            fail_silently=False,
        )
        
        logger.info(f"📧 Notification email sent to {recipient_email} for message ID {message.id}")

    except Exception as e:
        logger.error(f"❌ Notification email failed: {str(e)}")
