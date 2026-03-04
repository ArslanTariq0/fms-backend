"""
Huey periodic tasks for the purchase app.

Run the consumer with:
    python manage.py run_huey

The task `check_expiring_stock` fires every day at midnight (00:00)
and creates Notification records for each active user for any
PurchaseItem whose expiry_date is:

  • within EXPIRY_WARNING_DAYS  (default 30) → EXPIRY_WARNING
  • within EXPIRY_CRITICAL_DAYS (default  7) → EXPIRY_CRITICAL
  • already passed               (today >= expiry_date) → EXPIRY_EXPIRED

Deduplication: a notification for a given (purchase_item, type) is
only created once per day — duplicate check is done against
created_at__date = today.
"""

import logging
from datetime import date, timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from huey import crontab
from huey.contrib.djhuey import db_periodic_task

from notifications.models import Notification
from purchase.models import PurchaseItem

logger = logging.getLogger(__name__)
User = get_user_model()

WARNING_DAYS  = getattr(settings, "EXPIRY_WARNING_DAYS",  30)
CRITICAL_DAYS = getattr(settings, "EXPIRY_CRITICAL_DAYS",  7)


def _build_notification_payload(item, ntype, today):
    """Return (title, message) for a given item and notification type."""
    product_name = item.product.product_name
    supplier_name = item.purchase.supplier.name
    purchase_id = item.purchase_id
    expiry = item.expiry_date
    days_left = (expiry - today).days

    if ntype == Notification.NotificationType.EXPIRY_EXPIRED:
        title = f"Stock Expired: {product_name}"
        message = (
            f"The stock of '{product_name}' from supplier '{supplier_name}' "
            f"(Purchase #{purchase_id}) expired on {expiry}. "
            f"Please remove or dispose of the expired stock immediately."
        )
    elif ntype == Notification.NotificationType.EXPIRY_CRITICAL:
        title = f"Expiry Critical: {product_name} ({days_left} day(s) left)"
        message = (
            f"URGENT: The stock of '{product_name}' from supplier '{supplier_name}' "
            f"(Purchase #{purchase_id}) will expire on {expiry} — only {days_left} day(s) remaining. "
            f"Take immediate action."
        )
    else:  # EXPIRY_WARNING
        title = f"Expiry Warning: {product_name} ({days_left} day(s) left)"
        message = (
            f"The stock of '{product_name}' from supplier '{supplier_name}' "
            f"(Purchase #{purchase_id}) will expire on {expiry} in {days_left} day(s). "
            f"Plan accordingly."
        )

    return title, message


@db_periodic_task(crontab(minute="0", hour="0"))
def check_expiring_stock():
    """
    Runs daily at midnight.
    Scans all PurchaseItems with an expiry_date set and creates
    per-user Notification records for expiring / expired stock.
    """
    today = date.today()

    # Collect items that fall into any alert bucket
    expiring_items = (
        PurchaseItem.objects
        .filter(expiry_date__isnull=False)
        .select_related("product", "purchase__supplier")
    )

    users = list(User.objects.filter(is_active=True))
    if not users:
        logger.info("check_expiring_stock: no active users, skipping.")
        return

    created_total = 0

    for item in expiring_items:
        expiry = item.expiry_date
        days_left = (expiry - today).days

        # Determine which notification type applies
        if days_left < 0 or expiry == today:
            ntype = Notification.NotificationType.EXPIRY_EXPIRED
        elif days_left <= CRITICAL_DAYS:
            ntype = Notification.NotificationType.EXPIRY_CRITICAL
        elif days_left <= WARNING_DAYS:
            ntype = Notification.NotificationType.EXPIRY_WARNING
        else:
            continue  # still far away — no notification needed yet

        title, message = _build_notification_payload(item, ntype, today)

        for user in users:
            # Deduplication: skip if we already sent this type today for this item
            already_sent = Notification.objects.filter(
                user=user,
                purchase_item=item,
                notification_type=ntype,
                created_at__date=today,
            ).exists()

            if already_sent:
                continue

            Notification.objects.create(
                user=user,
                title=title,
                message=message,
                notification_type=ntype,
                purchase_item=item,
            )
            created_total += 1

    logger.info(
        "check_expiring_stock: created %d notification(s) for %d user(s).",
        created_total,
        len(users),
    )