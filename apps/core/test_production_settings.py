"""
Tests for the email part of config/settings/production.py, which the test run
does not load: it is imported here as a plain module with dummy values.
"""
import importlib
import logging.config
import os
from unittest.mock import patch

from django.conf import settings
from django.core import mail
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, override_settings
from django.utils.log import configure_logging

from apps.contacts.forms import ContactForm
from apps.core.log_filters import HourlyLimit

ENV = {
    'SECRET_KEY': 'dummy', 'IS_LOCAL': 'True',
    'DB_NAME': 'dummy', 'DB_USER': 'dummy', 'DB_PASSWORD': 'dummy',
    'EMAIL_HOST': 'smtp.example.test', 'EMAIL_PORT': '587',
    'EMAIL_HOST_USER': 'dummy', 'EMAIL_HOST_PASSWORD': 'dummy',
    'DEFAULT_FROM_EMAIL': 'noreply@example.test',
}
with patch.dict(os.environ, ENV):
    production = importlib.import_module('config.settings.production')


class ProductionEmailTest(SimpleTestCase):

    def test_smtp_gives_up_before_gunicorn_kills_the_worker(self):
        timeout = getattr(production, 'EMAIL_TIMEOUT', None)
        self.assertIsNotNone(timeout)
        self.assertLess(timeout, 30)  # timeout in gunicorn_config.py

    def test_error_emails_leave_from_the_verified_sender(self):
        self.assertEqual(getattr(production, 'SERVER_EMAIL', None), 'noreply@example.test')


class ProductionDatabaseTest(SimpleTestCase):

    def test_reused_connections_are_checked(self):
        database = production.DATABASES['default']
        self.assertTrue(database['CONN_MAX_AGE'])
        self.assertTrue(database.get('CONN_HEALTH_CHECKS'))


@override_settings(DEBUG=False, ADMINS=[('Admin', 'admin@example.test')])
class ProductionErrorEmailTest(SimpleTestCase):

    def setUp(self):
        config = {**production.LOGGING, 'handlers': {
            **production.LOGGING['handlers'],
            'console': {'class': 'logging.NullHandler'},
            'file': {'class': 'logging.NullHandler'},
        }}
        logging.config.dictConfig(config)
        self.addCleanup(configure_logging, settings.LOGGING_CONFIG, settings.LOGGING)
        self.client.raise_request_exception = False

    def test_wrong_host_is_not_emailed(self):
        response = self.client.get('/', headers={'host': 'bot.example'})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(mail.outbox, [])

    def test_real_errors_are_still_emailed(self):
        with patch('apps.contacts.views.ContactSuccessView.get', side_effect=RuntimeError):
            response = self.client.get('/contacts/success/')
        self.assertEqual(response.status_code, 500)
        self.assertEqual(len(mail.outbox), 1)

    def test_repeated_errors_send_a_few_emails(self):
        with patch('apps.contacts.views.ContactSuccessView.get', side_effect=RuntimeError):
            for _ in range(20):
                self.client.get('/contacts/success/')
        self.assertEqual(len(mail.outbox), 5)

    def test_emails_start_again_after_an_hour(self):
        limit = HourlyLimit(limit=1)
        with patch('apps.core.log_filters.time.monotonic', side_effect=[0, 3599, 3600]):
            self.assertEqual([limit.filter(None) for _ in range(3)], [True, False, True])

    def test_unreachable_captcha_is_emailed(self):
        form = ContactForm({'g-recaptcha-response': 'token'})
        with patch('django_recaptcha.client.recaptcha_request', side_effect=TimeoutError):
            with self.assertRaises(ValidationError):
                form.fields['captcha'].clean('token')
        self.assertEqual(len(mail.outbox), 1)

    def test_refused_requests_are_not_emailed(self):
        """Anyone can send them without a limit."""
        response = self.client.post('/contacts/', {f'f{i}': 1 for i in range(1001)})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(mail.outbox, [])
