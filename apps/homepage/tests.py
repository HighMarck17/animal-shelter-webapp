"""
Tests for the homepage app.
"""
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from conftest import DogFactory


class HomeStatsTest(TestCase):

    def test_adopted_dogs_are_no_longer_in_the_shelter(self):
        cache.clear()
        for status in ('available', 'medical', 'adopted'):
            DogFactory(status=status)
        stats = self.client.get(reverse('homepage:home')).context['stats']
        self.assertEqual(stats, {'total_dogs': 2, 'available_dogs': 1, 'adopted_dogs': 1})
