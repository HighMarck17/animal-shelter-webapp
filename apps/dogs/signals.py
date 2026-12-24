"""
Signals that invalidate the cache when data changes.
"""
from django.db import transaction # pyright: ignore[reportMissingModuleSource]
from django.db.models.signals import post_save, post_delete # pyright: ignore[reportMissingModuleSource]
from django.dispatch import receiver # pyright: ignore[reportMissingModuleSource]
from django.core.cache import cache # pyright: ignore[reportMissingModuleSource]
from .models import Dog, Breed


@receiver([post_save, post_delete], sender=Dog)
@receiver([post_save, post_delete], sender=Breed)
def invalidate_dog_cache(sender, **kwargs):
    """Clear the caches once the change is committed: before, a visit would
    cache the old data again."""
    transaction.on_commit(clear_dog_caches)


def clear_dog_caches():
    # A dog can be among the similar dogs of any other
    similar = [f'similar_dogs_{pk}' for pk in Dog.objects.values_list('pk', flat=True)]
    cache.delete_many(['homepage_featured_dogs', 'homepage_stats', 'dog_breeds_list', *similar])
