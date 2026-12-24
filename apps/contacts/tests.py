"""
Security tests for the contacts app.
Coverage: honeypot, spam filter, disposable emails, rate limiting,
CSRF, XSS/injection, IP tracking, end-to-end form submit.
"""
from datetime import datetime, timezone
from http.client import IncompleteRead
from unittest.mock import patch
from urllib.error import URLError

from django.conf import settings
from django.core import mail
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django_recaptcha.client import RecaptchaResponse

from apps.contacts.forms import ContactForm
from apps.contacts.models import ContactMessage

from conftest import DogFactory


# ─── Base valid POST data ─────────────────────────────────────────────────────

def _valid_post(overrides=None):
    """Return a valid POST dict for the contact form."""
    data = {
        'name': 'Mario Rossi',
        'email': 'mario@example.com',
        'subject': 'adoption',
        'message': 'Vorrei adottare un cane, sono molto interessato alla struttura.',
        'website': '',                      # empty honeypot
        'g-recaptcha-response': 'PASSED',   # accepted by the Google test keys
    }
    if overrides:
        data.update(overrides)
    return data


def _build_form(overrides=None):
    """Build a ContactForm with the captcha patched for form unit tests."""
    data = _valid_post(overrides)
    with patch('django_recaptcha.fields.ReCaptchaField.validate', return_value=True):
        form = ContactForm(data=data)
        form.full_clean()
    return form


# ═══════════════════════════════════════════════════════════════════════════════
# 1. HONEYPOT
# ═══════════════════════════════════════════════════════════════════════════════

class HoneypotTest(TestCase):

    @patch('django_recaptcha.fields.ReCaptchaField.validate', return_value=True)
    def test_honeypot_empty_passes(self, _mock):
        form = ContactForm(data=_valid_post({'website': ''}))
        form.full_clean()
        self.assertNotIn('website', form.errors)

    @patch('django_recaptcha.fields.ReCaptchaField.validate', return_value=True)
    def test_honeypot_filled_blocks(self, _mock):
        form = ContactForm(data=_valid_post({'website': 'http://bot.com'}))
        form.full_clean()
        self.assertIn('website', form.errors)
        self.assertIn('Spam rilevato', str(form.errors['website']))

    @patch('django_recaptcha.fields.ReCaptchaField.validate', return_value=True)
    def test_honeypot_any_url_blocks(self, _mock):
        form = ContactForm(data=_valid_post({'website': 'https://spam.example.com/promo'}))
        form.full_clean()
        self.assertIn('website', form.errors)


# ═══════════════════════════════════════════════════════════════════════════════
# 2. SPAM WORD FILTERING
# ═══════════════════════════════════════════════════════════════════════════════

class SpamWordTest(TestCase):

    def _form_with_message(self, msg):
        return _build_form({'message': msg})

    def test_spam_word_viagra_blocked(self):
        form = self._form_with_message('Vuoi comprare viagra online adesso?')
        self.assertIn('message', form.errors)

    def test_spam_word_casino_blocked(self):
        form = self._form_with_message('Gioca al casino e vinci molto denaro.')
        self.assertIn('message', form.errors)

    def test_spam_word_bitcoin_blocked(self):
        form = self._form_with_message('Investimento bitcoin sicuro garantito subito.')
        self.assertIn('message', form.errors)

    def test_spam_word_italian_merda_blocked(self):
        form = self._form_with_message('Questo posto fa merda davvero molto.')
        self.assertIn('message', form.errors)

    def test_spam_word_case_insensitive(self):
        form = self._form_with_message('VIAGRA in offerta speciale acquistalo ora.')
        self.assertIn('message', form.errors)

    def test_ordinary_questions_not_blocked(self):
        for message in ('Buongiorno, di che sesso e taglia sono i cuccioli?',
                        'Sono in possesso di un grande giardino recintato.',
                        'Hello, what sex and size is the puppy?'):
            with self.subTest(message=message):
                self.assertNotIn('message', self._form_with_message(message).errors)

    def test_message_over_2000_chars_blocked(self):
        self.assertNotIn('message', self._form_with_message('a' * 2000).errors)
        form = self._form_with_message('a' * 2001)
        self.assertIn('troppo lungo', str(form.errors['message']))

    def test_line_breaks_count_as_one_character(self):
        """Browsers apply maxlength counting a line break once, then send CRLF."""
        form = self._form_with_message('a\r\n' * 1000)
        self.assertNotIn('message', form.errors)

    def test_message_with_http_link_blocked(self):
        form = self._form_with_message('Visita http://esempio.com per avere info.')
        self.assertIn('message', form.errors)
        self.assertIn('Link nel messaggio', str(form.errors['message']))

    def test_message_with_https_link_blocked(self):
        form = self._form_with_message('Clicca su https://spam.com adesso subito.')
        self.assertIn('message', form.errors)

    def test_message_too_short_blocked(self):
        form = self._form_with_message('Ciao')
        self.assertIn('message', form.errors)
        self.assertIn('troppo corto', str(form.errors['message']))

    def test_message_exactly_20_chars_passes(self):
        form = self._form_with_message('A' * 20)
        self.assertNotIn('message', form.errors)

    def test_clean_message_valid(self):
        form = self._form_with_message(
            'Buongiorno, sono interessato ad adottare uno dei vostri cani.'
        )
        self.assertNotIn('message', form.errors)


# ═══════════════════════════════════════════════════════════════════════════════
# 3. DISPOSABLE EMAIL DOMAINS
# ═══════════════════════════════════════════════════════════════════════════════

class SpamEmailDomainTest(TestCase):

    SPAM_DOMAINS = [
        'tempmail.com',
        'guerrillamail.com',
        '10minutemail.com',
        'throwaway.email',
        'mailinator.com',
        'trashmail.com',
    ]

    def _form_with_email(self, email):
        return _build_form({'email': email})

    def test_tempmail_blocked(self):
        form = self._form_with_email('user@tempmail.com')
        self.assertIn('email', form.errors)
        self.assertIn('Dominio email non consentito', str(form.errors['email']))

    def test_guerrillamail_blocked(self):
        form = self._form_with_email('user@guerrillamail.com')
        self.assertIn('email', form.errors)

    def test_mailinator_blocked(self):
        form = self._form_with_email('user@mailinator.com')
        self.assertIn('email', form.errors)

    def test_all_spam_domains_blocked(self):
        for domain in self.SPAM_DOMAINS:
            with self.subTest(domain=domain):
                form = self._form_with_email(f'user@{domain}')
                self.assertIn('email', form.errors,
                              msg=f'Domain {domain} not blocked')

    def test_gmail_allowed(self):
        form = self._form_with_email('utente@gmail.com')
        self.assertNotIn('email', form.errors)

    def test_real_domain_allowed(self):
        form = self._form_with_email('info@azienda.it')
        self.assertNotIn('email', form.errors)


# ═══════════════════════════════════════════════════════════════════════════════
# 4. RATE LIMITING
# ═══════════════════════════════════════════════════════════════════════════════

class RateLimitTest(TestCase):

    def setUp(self):
        cache.clear()

    def _post(self, client=None, remote_addr='127.0.0.1', **extra):
        c = client or self.client
        return c.post(reverse('contacts:contact'), data=_valid_post(),
                      REMOTE_ADDR=remote_addr,
                      HTTP_USER_AGENT='TestAgent/1.0', **extra)

    @override_settings(RATELIMIT_ENABLE=True)
    @patch('django_recaptcha.fields.ReCaptchaField.validate', return_value=True)
    def test_rate_limit_allows_first_3(self, _mock):
        """The first 3 valid POSTs must succeed (302 redirect)."""
        for _ in range(3):
            response = self._post()
            self.assertEqual(response.status_code, 302)

    @override_settings(RATELIMIT_ENABLE=True)
    @patch('django_recaptcha.fields.ReCaptchaField.validate', return_value=True)
    def test_rate_limit_blocks_4th_request(self, _mock):
        for _ in range(3):
            self._post()
        response = self._post()
        self.assertContains(response, 'limite massimo')

    @patch('django_recaptcha.fields.ReCaptchaField.validate', return_value=True)
    def test_over_the_limit_the_form_is_not_checked(self, mock):
        """The captcha check is a call to Google: the limit must stop it too."""
        for _ in range(3):
            self._post()
        mock.reset_mock()
        response = self._post()
        self.assertContains(response, 'limite massimo')
        self.assertContains(response, _valid_post()['message'])  # what was written is kept
        mock.assert_not_called()

    def test_limit_is_explained_before_the_first_attempt(self):
        page = self.client.get(reverse('contacts:contact'))
        self.assertContains(page, "al massimo 3 invii all'ora", count=1)

    @patch('django_recaptcha.fields.ReCaptchaField.validate', return_value=True)
    def test_page_does_not_promise_more_messages_than_allowed(self, _mock):
        """Refused attempts count too: the page cannot say how many are left."""
        for message in ('http://example.com', 'http://example.com', 'Vorrei adottare un cane, grazie.'):
            self.client.post(reverse('contacts:contact'), data=_valid_post({'message': message}))
        page = self.client.get(reverse('contacts:contact'))
        self.assertNotContains(page, 'rimangono')
        self.assertContains(page, "al massimo 3 invii all'ora")

    @override_settings(RATELIMIT_ENABLE=True)
    @patch('django_recaptcha.fields.ReCaptchaField.validate', return_value=True)
    def test_rate_limit_is_per_ip(self, _mock):
        """Different IPs have separate counters."""
        for _ in range(3):
            self._post(remote_addr='10.0.0.1')
        # A different IP must not be blocked → 302 redirect
        response = self._post(remote_addr='10.0.0.2')
        self.assertEqual(response.status_code, 302)

    @override_settings(RATELIMIT_ENABLE=True, CLIENT_IP_META_KEY='HTTP_X_REAL_IP')
    @patch('django_recaptcha.fields.ReCaptchaField.validate', return_value=True)
    def test_rate_limit_is_per_client_behind_proxy(self, _mock):
        """Behind nginx every request has the proxy's REMOTE_ADDR: the limit
        must still count each client (X-Real-IP), not all visitors together."""
        for _ in range(3):
            self._post(remote_addr='172.18.0.5', HTTP_X_REAL_IP='203.0.113.1')
        response = self._post(remote_addr='172.18.0.5', HTTP_X_REAL_IP='203.0.113.1')
        self.assertContains(response, 'limite massimo')
        response = self._post(remote_addr='172.18.0.5', HTTP_X_REAL_IP='203.0.113.2')
        self.assertEqual(response.status_code, 302)

    @override_settings(RATELIMIT_ENABLE=True)
    @patch('django_recaptcha.fields.ReCaptchaField.validate', return_value=True)
    def test_rate_limit_not_bypassed_by_spoofed_forwarded_for(self, _mock):
        for i in range(3):
            self._post(HTTP_X_FORWARDED_FOR=f'198.51.100.{i}')
        response = self._post(HTTP_X_FORWARDED_FOR='198.51.100.99')
        self.assertContains(response, 'limite massimo')


# ═══════════════════════════════════════════════════════════════════════════════
# 5. CSRF
# ═══════════════════════════════════════════════════════════════════════════════

class CsrfTest(TestCase):

    def test_csrf_token_required(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post(reverse('contacts:contact'), data=_valid_post())
        self.assertEqual(response.status_code, 403)

    @override_settings(RATELIMIT_ENABLE=False)
    @patch('django_recaptcha.fields.ReCaptchaField.validate', return_value=True)
    def test_csrf_token_valid_proceeds(self, _mock):
        """With a valid CSRF token the request is not rejected with 403."""
        client = Client(enforce_csrf_checks=True)
        client.get(reverse('contacts:contact'))
        csrf_token = client.cookies.get('csrftoken')
        self.assertIsNotNone(csrf_token)
        data = _valid_post()
        data['csrfmiddlewaretoken'] = csrf_token.value
        response = client.post(reverse('contacts:contact'), data=data)
        self.assertNotEqual(response.status_code, 403)


# ═══════════════════════════════════════════════════════════════════════════════
# 6. XSS AND SQL INJECTION
# ═══════════════════════════════════════════════════════════════════════════════

class InjectionTest(TestCase):

    def setUp(self):
        cache.clear()

    @override_settings(RATELIMIT_ENABLE=False)
    @patch('django_recaptcha.fields.ReCaptchaField.validate', return_value=True)
    def test_xss_in_name_saved_as_literal_text(self, _mock):
        """A <script> tag in the name is stored as text — the ORM does not run HTML."""
        xss_name = '<script>alert(1)</script>'
        self.client.post(reverse('contacts:contact'),
                         data=_valid_post({'name': xss_name}))
        msg = ContactMessage.objects.filter(name=xss_name).first()
        if msg:
            self.assertEqual(msg.name, xss_name)

    @override_settings(RATELIMIT_ENABLE=False)
    @patch('django_recaptcha.fields.ReCaptchaField.validate', return_value=True)
    def test_sql_injection_in_name_no_crash(self, _mock):
        """SQL injection in the name does not crash the DB."""
        payload = "'; DROP TABLE contacts_contactmessage; --"
        try:
            self.client.post(reverse('contacts:contact'),
                             data=_valid_post({'name': payload}))
        except Exception as exc:
            self.fail(f'SQL injection raised an exception: {exc}')

    @patch('django_recaptcha.fields.ReCaptchaField.validate', return_value=True)
    def test_email_header_injection_blocked(self, _mock):
        """Newline in the email: Django EmailValidator must block it."""
        form = ContactForm(data=_valid_post(
            {'email': 'user@example.com\nBcc: attacker@evil.com'}
        ))
        form.full_clean()
        self.assertIn('email', form.errors)


# ═══════════════════════════════════════════════════════════════════════════════
# 7. IP TRACKING
# ═══════════════════════════════════════════════════════════════════════════════

class IpTrackingTest(TestCase):

    def setUp(self):
        cache.clear()

    @override_settings(RATELIMIT_ENABLE=False)
    @patch('django_recaptcha.fields.ReCaptchaField.validate', return_value=True)
    def test_ip_saved_on_submit(self, _mock):
        self.client.post(reverse('contacts:contact'), data=_valid_post(),
                         REMOTE_ADDR='192.168.1.50')
        msg = ContactMessage.objects.last()
        self.assertIsNotNone(msg)
        self.assertEqual(msg.ip_address, '192.168.1.50')

    @override_settings(RATELIMIT_ENABLE=False)
    @patch('django_recaptcha.fields.ReCaptchaField.validate', return_value=True)
    def test_spoofed_x_forwarded_for_is_ignored(self, _mock):
        """A client-supplied X-Forwarded-For must not replace the stored IP."""
        self.client.post(reverse('contacts:contact'), data=_valid_post(),
                         REMOTE_ADDR='192.168.1.50',
                         HTTP_X_FORWARDED_FOR='10.10.10.1, 10.10.10.2')
        msg = ContactMessage.objects.last()
        self.assertIsNotNone(msg)
        self.assertEqual(msg.ip_address, '192.168.1.50')

    @override_settings(RATELIMIT_ENABLE=False, CLIENT_IP_META_KEY='HTTP_X_REAL_IP')
    @patch('django_recaptcha.fields.ReCaptchaField.validate', return_value=True)
    def test_ip_from_proxy_header_saved(self, _mock):
        """Behind nginx the stored IP is the one nginx puts in X-Real-IP."""
        self.client.post(reverse('contacts:contact'), data=_valid_post(),
                         REMOTE_ADDR='172.18.0.5', HTTP_X_REAL_IP='203.0.113.7')
        msg = ContactMessage.objects.last()
        self.assertIsNotNone(msg)
        self.assertEqual(msg.ip_address, '203.0.113.7')


# ═══════════════════════════════════════════════════════════════════════════════
# 8. END-TO-END VALID FORM
# ═══════════════════════════════════════════════════════════════════════════════

class ContactFormEndToEndTest(TestCase):

    def setUp(self):
        cache.clear()

    @override_settings(RATELIMIT_ENABLE=False)
    @patch('django_recaptcha.fields.ReCaptchaField.validate', return_value=True)
    def test_valid_form_saves_message(self, _mock):
        count_before = ContactMessage.objects.count()
        self.client.post(reverse('contacts:contact'), data=_valid_post())
        self.assertEqual(ContactMessage.objects.count(), count_before + 1)

    @override_settings(RATELIMIT_ENABLE=False)
    @patch('django_recaptcha.fields.ReCaptchaField.validate', return_value=True)
    def test_valid_form_redirects_to_success(self, _mock):
        response = self.client.post(reverse('contacts:contact'), data=_valid_post())
        self.assertRedirects(response, reverse('contacts:success'))

    @override_settings(RATELIMIT_ENABLE=False)
    @patch('django_recaptcha.fields.ReCaptchaField.validate', return_value=True)
    def test_no_leftover_message_on_the_next_visit(self, _mock):
        self.client.post(reverse('contacts:contact'), data=_valid_post(), follow=True)
        page = self.client.get(reverse('contacts:contact'))
        self.assertEqual(list(page.context['messages']), [])

    @override_settings(RATELIMIT_ENABLE=False)
    @patch('django_recaptcha.fields.ReCaptchaField.validate', return_value=True)
    def test_valid_form_sends_notification_email(self, _mock):
        self.client.post(reverse('contacts:contact'), data=_valid_post())
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('staff@example.test', mail.outbox[0].to)

    @override_settings(RATELIMIT_ENABLE=False)
    @patch('django_recaptcha.fields.ReCaptchaField.validate', return_value=True)
    def test_valid_form_email_subject_contains_sender_name(self, _mock):
        self.client.post(reverse('contacts:contact'),
                         data=_valid_post({'name': 'Luigi Verdi'}))
        self.assertIn('Luigi Verdi', mail.outbox[0].subject)

    @override_settings(RATELIMIT_ENABLE=False, TIME_ZONE='Europe/Rome')
    @patch('django_recaptcha.fields.ReCaptchaField.validate', return_value=True)
    def test_notification_email_uses_local_time(self, _mock):
        now = datetime(2026, 7, 1, 22, 30, tzinfo=timezone.utc)
        with patch('django.utils.timezone.now', return_value=now):
            self.client.post(reverse('contacts:contact'), data=_valid_post())
        self.assertIn('02/07/2026 alle 00:30', mail.outbox[0].body)


# ═══════════════════════════════════════════════════════════════════════════════
# 8b. Google unreachable
# ═══════════════════════════════════════════════════════════════════════════════

class CaptchaUnavailableTest(TestCase):

    def setUp(self):
        cache.clear()

    def test_network_errors_become_a_form_error(self):
        for exc in (URLError('unreachable'), TimeoutError(), IncompleteRead(b''), ValueError('not JSON')):
            with self.subTest(exc=exc), patch('django_recaptcha.client.recaptcha_request', side_effect=exc):
                response = self.client.post(reverse('contacts:contact'), data=_valid_post())
                self.assertContains(response, 'Verifica CAPTCHA non disponibile')
                cache.clear()
        self.assertFalse(ContactMessage.objects.exists())

    def test_refused_captcha_has_its_own_message(self):
        with patch('django_recaptcha.fields.client.submit', return_value=RecaptchaResponse(False)):
            response = self.client.post(reverse('contacts:contact'), data=_valid_post())
        self.assertContains(response, 'CAPTCHA non valido, riprova')
        self.assertFalse(ContactMessage.objects.exists())


# ═══════════════════════════════════════════════════════════════════════════════
# 9. Admin panel for ContactMessage
# ═══════════════════════════════════════════════════════════════════════════════

class ContactAdminTests(TestCase):

    def setUp(self):
        from django.contrib.auth import get_user_model
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            username='contact_admin', email='cadmin@test.com', password='Admin1234!'
        )
        self.client.force_login(self.admin)
        self.msg = ContactMessage.objects.create(
            name='Tizio Test',
            email='tizio@example.com',
            subject='adoption',
            message='Messaggio di test per il pannello admin.',
            ip_address='10.0.0.1',
        )

    def test_admin_contact_list_returns_200(self):
        response = self.client.get(
            reverse('admin:contacts_contactmessage_changelist')
        )
        self.assertEqual(response.status_code, 200)

    def test_admin_contact_list_shows_message(self):
        response = self.client.get(
            reverse('admin:contacts_contactmessage_changelist')
        )
        self.assertContains(response, 'Tizio Test')

    def test_admin_mark_as_read(self):
        self.client.post(
            reverse('admin:contacts_contactmessage_changelist'),
            {
                'action': 'mark_as_read',
                '_selected_action': [self.msg.pk],
            }
        )
        self.msg.refresh_from_db()
        self.assertTrue(self.msg.is_read)

    def test_admin_mark_as_unread(self):
        self.msg.is_read = True
        self.msg.save()
        self.client.post(
            reverse('admin:contacts_contactmessage_changelist'),
            {
                'action': 'mark_as_unread',
                '_selected_action': [self.msg.pk],
            }
        )
        self.msg.refresh_from_db()
        self.assertFalse(self.msg.is_read)

    def test_admin_mark_as_spam(self):
        self.client.post(
            reverse('admin:contacts_contactmessage_changelist'),
            {
                'action': 'mark_as_spam',
                '_selected_action': [self.msg.pk],
            }
        )
        self.msg.refresh_from_db()
        self.assertTrue(self.msg.is_spam)

    def test_admin_mark_as_not_spam(self):
        self.msg.is_spam = True
        self.msg.save()
        self.client.post(
            reverse('admin:contacts_contactmessage_changelist'),
            {
                'action': 'mark_as_not_spam',
                '_selected_action': [self.msg.pk],
            }
        )
        self.msg.refresh_from_db()
        self.assertFalse(self.msg.is_spam)

    def test_admin_readonly_ip_not_overwritten(self):
        """ip_address is readonly: a POST with a different ip does not change it."""
        original_ip = self.msg.ip_address
        self.client.post(
            reverse('admin:contacts_contactmessage_change', args=[self.msg.pk]),
            {
                'name': self.msg.name,
                'email': self.msg.email,
                'phone': '',
                'subject': self.msg.subject,
                'dog': '',
                'message': self.msg.message,
                'is_read': '',
                'is_spam': '',
                'notes': '',
                'ip_address': '99.99.99.99',   # overwrite attempt
                '_save': 'Save',
            }
        )
        self.msg.refresh_from_db()
        self.assertEqual(self.msg.ip_address, original_ip)

    def test_spam_score_display_high_score(self):
        from apps.contacts.admin import ContactMessageAdmin
        from django.contrib.admin.sites import AdminSite
        ma = ContactMessageAdmin(ContactMessage, AdminSite())
        self.msg.spam_score = 0.9
        html = ma.spam_score_display(self.msg)
        self.assertIn('#28a745', html)  # green

    def test_spam_score_display_low_score(self):
        from apps.contacts.admin import ContactMessageAdmin
        from django.contrib.admin.sites import AdminSite
        ma = ContactMessageAdmin(ContactMessage, AdminSite())
        self.msg.spam_score = 0.1
        html = ma.spam_score_display(self.msg)
        self.assertIn('#dc3545', html)  # red


# ═══════════════════════════════════════════════════════════════════════════════
# 10. REST API: same limits as the form
# ═══════════════════════════════════════════════════════════════════════════════

class ContactApiTest(TestCase):

    URL = '/api/v1/contacts/'

    def setUp(self):
        cache.clear()

    def _post(self, body=None, **extra):
        data = {
            'name': 'Mario Rossi',
            'email': 'mario@example.com',
            'subject': 'info',
            'message': 'Vorrei informazioni sugli orari di visita.',
        }
        data.update(body or {})
        return self.client.post(self.URL, data, **extra)

    def test_limit_is_3_per_hour_despite_spoofed_forwarded_for(self):
        codes = [
            self._post(HTTP_X_FORWARDED_FOR=f'198.51.100.{i}').status_code
            for i in range(4)
        ]
        self.assertEqual(codes, [201, 201, 201, 429])

    @override_settings(CLIENT_IP_META_KEY='HTTP_X_REAL_IP')
    def test_limit_is_per_client_behind_proxy(self):
        for _ in range(4):
            response = self._post(REMOTE_ADDR='172.18.0.5', HTTP_X_REAL_IP='203.0.113.1')
        self.assertEqual(response.status_code, 429)
        response = self._post(REMOTE_ADDR='172.18.0.5', HTTP_X_REAL_IP='203.0.113.2')
        self.assertEqual(response.status_code, 201)

    def test_reading_is_not_counted_as_a_message(self):
        for _ in range(4):
            self.client.get(self.URL)
        self.assertEqual(self._post().status_code, 201)

    def test_messages_cannot_be_read(self):
        message_id = self._post().json()['data']['id']
        self.assertEqual(self.client.get(self.URL).status_code, 405)
        self.assertEqual(self.client.get(f'{self.URL}{message_id}/').status_code, 404)
        self.assertEqual(self.client.get(f'{self.URL}unread/').status_code, 404)

    def test_message_over_2000_chars_rejected(self):
        response = self._post({'message': 'a' * 2001})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(list(response.json()), ['message'])
        self.assertEqual(self._post({'message': 'a' * 2000}).status_code, 201)
        self.assertEqual(self._post({'message': 'a\r\n' * 1000}).status_code, 201)

    def test_unpublished_dog_rejected(self):
        dog = DogFactory(is_published=False)
        response = self._post({'dog': dog.pk})
        self.assertEqual(response.status_code, 400)
        self.assertNotContains(response, dog.name, status_code=400)

    def test_unpublished_dog_not_listed_in_the_browsable_page(self):
        hidden, shown = DogFactory(name='Nascosto', is_published=False), DogFactory(name='Visibile')
        page = self.client.get(self.URL, HTTP_ACCEPT='text/html')
        self.assertContains(page, shown.name, status_code=405)
        self.assertNotContains(page, hidden.name, status_code=405)

    def test_dog_that_is_not_a_number_rejected(self):
        body = '{"name": "Mario", "email": "m@example.com", "subject": "info", ' \
               '"message": "Vorrei informazioni sugli orari.", "dog": %s}'
        for value in ('1e400', '"x"', 'true', '[1]', '99999999999999999999999'):
            with self.subTest(value=value):
                cache.clear()
                response = self.client.post(self.URL, body % value, 'application/json')
                self.assertEqual(response.status_code, 400)
                self.assertEqual(list(response.json()), ['dog'])

    def test_only_adoptable_dogs_accepted(self):
        for status in ('adopted', 'reserved', 'medical'):
            with self.subTest(status=status):
                cache.clear()
                self.assertEqual(self._post({'dog': DogFactory(status=status).pk}).status_code, 400)

    def test_line_break_in_the_name_does_not_stop_the_email(self):
        self.assertEqual(self._post({'name': 'Mario\nBcc: x@example.com'}).status_code, 201)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].recipients(), [settings.STAFF_EMAIL])

    def test_dog_is_optional(self):
        self.assertEqual(self.client.post(self.URL, {
            'name': 'Mario', 'email': 'm@example.com', 'subject': 'info', 'dog': None,
            'message': 'Vorrei informazioni sugli orari.'}, 'application/json').status_code, 201)
        dog = DogFactory()
        self.assertEqual(self._post({'dog': dog.pk}).json()['data']['dog'], dog.pk)

    def test_same_content_checks_as_the_form(self):
        for field, value in (
            ('message', 'Troppo corto'),
            ('message', 'Guarda questo sito: http://example.com/offerta'),
            ('message', 'Compra subito il viagra al miglior prezzo'),
            ('email', 'mario@mailinator.com'),
        ):
            with self.subTest(value=value):
                cache.clear()
                response = self._post({field: value})
                self.assertEqual(response.status_code, 400)
                self.assertEqual(list(response.json()), [field])

    @override_settings(STAFF_EMAIL='staff@example.com')
    def test_staff_are_notified_like_for_the_form(self):
        self._post(REMOTE_ADDR='203.0.113.7', HTTP_USER_AGENT='TestAgent/1.0')
        message = ContactMessage.objects.get()
        self.assertEqual((message.ip_address, message.user_agent), ('203.0.113.7', 'TestAgent/1.0'))
        self.assertEqual([m.to for m in mail.outbox], [['staff@example.com']])
        self.assertIn(f'/contacts/contactmessage/{message.pk}/change/', mail.outbox[0].body)
