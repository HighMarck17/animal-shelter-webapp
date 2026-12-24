"""
Tests for the homepage app.
"""
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from apps.faq.models import FAQ, FAQCategory
from conftest import DogFactory


class HomeStatsTest(TestCase):

    def test_adopted_dogs_are_no_longer_in_the_shelter(self):
        cache.clear()
        for status in ('available', 'medical', 'adopted'):
            DogFactory(status=status)
        stats = self.client.get(reverse('homepage:home')).context['stats']
        self.assertEqual(stats, {'total_dogs': 2, 'available_dogs': 1, 'adopted_dogs': 1})


class HomeFaqTest(TestCase):

    def setUp(self):
        cache.clear()
        self.faq = FAQ.objects.create(
            question='Domanda di prova?', answer='Risposta',
            category=FAQCategory.objects.create(name='Adozione'))
        self.home = reverse('homepage:home')
        self.client.get(self.home)

    def test_changes_show_at_once(self):
        self.faq.question = 'Domanda corretta?'
        with self.captureOnCommitCallbacks(execute=True):
            self.faq.save()
        self.assertContains(self.client.get(self.home), 'Domanda corretta?')
        self.faq.is_published = False
        with self.captureOnCommitCallbacks(execute=True):
            self.faq.save()
        self.assertNotContains(self.client.get(self.home), 'Domanda corretta?')

    def test_deleted_question_disappears_at_once(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.faq.delete()
        self.assertNotContains(self.client.get(self.home), 'Domanda di prova?')

    def test_questions_can_be_reached_with_the_keyboard(self):
        for url in (self.home, reverse('faq:list')):
            self.assertContains(self.client.get(url),
                                '<div class="faq-question" role="button" tabindex="0" aria-expanded="false">')
