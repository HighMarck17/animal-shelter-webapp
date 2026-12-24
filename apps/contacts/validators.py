"""
Content checks shared by the contact form and the API.
"""
from django.core.exceptions import ValidationError # pyright: ignore[reportMissingModuleSource]


def check_message(message):
    """Validate the message content."""
    # Prevent short messages
    if len(message) < 20: # TODO: move this value to settings / the env file?
        raise ValidationError('Il messaggio è troppo corto (minimo 20 caratteri)')

    # Browsers count a line break as one character but send it as CRLF
    if len(message.replace('\r\n', '\n')) > 2000:
        raise ValidationError('Il messaggio è troppo lungo (massimo 2000 caratteri)')

    # Prevent links (spam indicator)
    if 'http' in message.lower():
        raise ValidationError('Link nel messaggio')

    # Common spam words (only a few; TODO: maintain a fuller list in a dedicated file)
    spam_words = ['viagra', 'casino', 'lottery', 'prize',
                  'crypto', 'bitcoin', 'free money', 'merda',
                  'cazzo', 'porco dio',
                  'dio cane', 'click here', 'subscribe', 'buy now']
    message_lower = message.lower()
    for word in spam_words:
        if word in message_lower:
            raise ValidationError('Contenuto non consentito rilevato')

    return message


def check_email(email):
    """Block disposable/spam email domains."""
    # Only a few; TODO: maintain a fuller list in a dedicated file
    spam_domains = [
        'tempmail.com', 'guerrillamail.com', '10minutemail.com',
        'throwaway.email', 'mailinator.com', 'trashmail.com'
    ]
    if email.split('@')[-1].lower() in spam_domains:
        raise ValidationError('Dominio email non consentito')

    return email
