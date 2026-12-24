"""
Contacts app forms - with security and spam protections
"""
import logging
from http.client import HTTPException

from django import forms # pyright: ignore[reportMissingModuleSource]
from django_recaptcha.fields import ReCaptchaField # pyright: ignore[reportMissingImports]
from django_recaptcha.widgets import ReCaptchaV2Checkbox # pyright: ignore[reportMissingImports]
from .models import ContactMessage
from .validators import check_email, check_message

logger = logging.getLogger(__name__)


class ContactReCaptchaField(ReCaptchaField):
    """The library turns only HTTPError into a form error: any other failure
    while calling Google (network, broken reply) would answer HTTP 500."""

    def validate(self, value):
        try:
            super().validate(value)
        except (OSError, HTTPException, ValueError) as exc:
            logger.error(f"reCAPTCHA verification unavailable: {exc!r}")
            raise forms.ValidationError(self.error_messages['captcha_error'], code='captcha_error')


class ContactForm(forms.ModelForm):
    """Contact message form with spam protections."""
    
    # === CAPTCHA (Google reCAPTCHA) ===
    captcha = ContactReCaptchaField(
        widget=ReCaptchaV2Checkbox(
            attrs={
                'data-theme': 'light',
                'data-size': 'normal',
            }
        ),
        label='Verifica di sicurezza',
        error_messages={
            'required': 'Per favore completa la verifica CAPTCHA',
            'captcha_invalid': 'CAPTCHA non valido, riprova',
            'captcha_error': 'Verifica CAPTCHA non disponibile, riprova tra qualche minuto'
        }
    )
    
    # === HONEYPOT (hidden field to catch bots) ===
    website = forms.URLField(
        required=False,
        assume_scheme='https',
        widget=forms.TextInput(attrs={
            'style': 'position:absolute;left:-5000px;',
            'tabindex': '-1',
            'autocomplete': 'off',
            'aria-hidden': 'true',
        }),
        label='Sito web (non compilare)'
    )
    
    class Meta:
        model = ContactMessage
        fields = ['name', 'email', 'phone', 'subject', 'dog', 'message']
        widgets = {
            'name': forms.TextInput(attrs={
                'placeholder': 'Il tuo nome completo',
                'class': 'form-control',
                'required': True,
                'minlength': 3,
                'maxlength': 100,
            }),
            'email': forms.EmailInput(attrs={
                'placeholder': 'la.tua@email.com',
                'class': 'form-control',
                'required': True,
            }),
            'phone': forms.TextInput(attrs={
                'placeholder': '+39 123 456 7890 (opzionale)',
                'class': 'form-control',
                'pattern': r'[\d\s\+\-\(\)]+',
            }),
            'subject': forms.Select(attrs={
                'class': 'form-control',
                'required': True,
            }),
            'dog': forms.Select(attrs={
                'class': 'form-control'
            }),
            'message': forms.Textarea(attrs={
                'placeholder': 'Scrivi qui il tuo messaggio...',
                'rows': 6,
                'class': 'form-control',
                'required': True,
                'minlength': 20, # TODO: move this value to settings / the env file? (see clean_message)
                'maxlength': 2000,
            }),
        }
        labels = {
            'name': 'Nome completo *',
            'email': 'Email *',
            'phone': 'Telefono',
            'subject': 'Oggetto *',
            'dog': 'Cane di interesse',
            'message': 'Messaggio *',
        }
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from apps.dogs.models import Dog
        self.fields['dog'].queryset = Dog.objects.filter(
            status='available',
            is_published=True
        ).order_by('name')
        self.fields['dog'].empty_label = 'Nessun cane specifico'
    
    def clean_website(self):
        """Honeypot validation - if filled in = BOT."""
        website = self.cleaned_data.get('website')
        if website:
            raise forms.ValidationError('Spam rilevato')
        return website
    
    def clean_message(self):
        return check_message(self.cleaned_data.get('message'))

    def clean_email(self):
        return check_email(self.cleaned_data.get('email'))
