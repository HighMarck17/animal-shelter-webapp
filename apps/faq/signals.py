"""
Signals that invalidate the cache when data changes.
"""
from django.core.cache import cache # pyright: ignore[reportMissingModuleSource]
from django.db import transaction # pyright: ignore[reportMissingModuleSource]
from django.db.models.signals import post_save, post_delete # pyright: ignore[reportMissingModuleSource]
from django.dispatch import receiver # pyright: ignore[reportMissingModuleSource]
from .models import FAQ


@receiver([post_save, post_delete], sender=FAQ)
def invalidate_faq_cache(sender, **kwargs):
    """The homepage shows the first questions."""
    transaction.on_commit(lambda: cache.delete('homepage_featured_faqs'))
