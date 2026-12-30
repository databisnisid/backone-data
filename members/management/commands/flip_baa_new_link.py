"""C86: flip every BAA status `New Link` to `Active Link`.

Runs monthly from `dockerize/cronjobs` (5 0 1 * *, container TZ Asia/Jakarta).
One atomic step: snapshot ids, update, then one audit row per site under a
single `batch_id` (V92/V93/V94). A missing lookup row exits 0 (C87).
"""

import uuid

from django.core.management.base import BaseCommand
from django.db import transaction

from members.models import BaaStatus, Members, SiteChangeLog


class Command(BaseCommand):
    help = "Flip BAA status New Link to Active Link (C86/V92)."

    @transaction.atomic
    def handle(self, *args, **options):
        new_link = BaaStatus.objects.filter(name="New Link").first()
        active = BaaStatus.objects.filter(name="Active Link").first()
        if new_link is None or active is None:
            return
        ids = list(
            Members.objects.filter(baa_status_category_id=new_link.pk).values_list(
                "pk", flat=True
            )
        )
        if not ids:
            return
        Members.objects.filter(pk__in=ids).update(baa_status_category_id=active.pk)
        batch_id = uuid.uuid4()
        SiteChangeLog.objects.bulk_create(
            SiteChangeLog(
                member_id=pk,
                user=None,
                batch_id=batch_id,
                action="auto",
                field="baa_status_category",
                old_value="New Link",
                new_value="Active Link",
            )
            for pk in ids
        )
        self.stdout.write("Flipped %d site(s)." % len(ids))
