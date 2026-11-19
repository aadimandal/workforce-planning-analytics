"""Sponsor controls around the preserved generic optimizer."""
def validate_sponsor_settings(settings,hypothetical=False):
    if settings.capacity>8 and not hypothetical:
        raise ValueError('Westfield supports at most eight simultaneous membership trainers. Select hypothetical expansion to study capacities 9–12.')
    if settings.min_trainers<2:raise ValueError('Maintain at least two membership trainers throughout operating hours.')
    if settings.athletes_per_trainer>4:raise ValueError('Four athletes per trainer is the sponsor capacity ceiling.')
    return 'Hypothetical expansion or alternative location' if settings.capacity>8 else 'Westfield capacity'
