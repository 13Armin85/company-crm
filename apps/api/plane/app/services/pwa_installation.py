from django.db import transaction
from django.utils import timezone
from plane.db.models import Profile, User

PROMPT_KEY = 'hamkar_pwa_install_prompt_seen_at'


def claim_install_prompt(user):
    with transaction.atomic():
        User.objects.select_for_update().get(pk=user.pk)
        profile, _ = Profile.objects.get_or_create(user=user)
        profile = Profile.objects.select_for_update().get(pk=profile.pk)
        theme = dict(profile.theme) if isinstance(profile.theme,dict) else {}
        show = not bool(theme.get(PROMPT_KEY))
        if show:
            theme[PROMPT_KEY] = timezone.now().isoformat()
            profile.theme = theme
            profile.save(update_fields=['theme','updated_at'])
    return show
