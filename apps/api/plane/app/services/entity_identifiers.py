"""Stable display identifiers for records backed by the entity engine."""


def format_record_number(entity, sequence):
    config = entity.numbering or {}
    prefix = str(config.get("prefix", entity.code.upper()))[:60]
    padding = max(0, min(12, int(config.get("padding", 5))))
    numeric = str(sequence).zfill(padding)
    # The canonical work entity uses the ticket-style prefix immediately before
    # the sequence. Historical identifiers stay exactly as they were issued.
    separator = "" if entity.code == "ticket" else "-"
    return f"{prefix}{separator}{numeric}"


def allocate_record_number(entity):
    """Allocate under the existing counter lock, including numbers imported from another database."""
    import re
    from django.db.models import DecimalField, Max
    from django.db.models.functions import Cast, Substr
    from plane.db.models import EntityRecord, SystemIdentifierCounter

    counter = SystemIdentifierCounter.locked(f"entity:{entity.id}", "default")
    number = format_record_number(entity, counter.advance())
    if EntityRecord.all_objects.filter(entity=entity, number=number).exists():
        config = entity.numbering or {}
        prefix = str(config.get("prefix", entity.code.upper()))[:60] + ("" if entity.code == "ticket" else "-")
        highest = EntityRecord.all_objects.filter(
            entity=entity, number__regex=rf"^{re.escape(prefix)}[0-9]+$"
        ).aggregate(value=Max(Cast(Substr("number", len(prefix) + 1), DecimalField(max_digits=120, decimal_places=0))))[
            "value"
        ]
        number = format_record_number(entity, counter.advance(int(highest or 0)))
    return number
