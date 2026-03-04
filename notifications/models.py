from django.db import models
from django.contrib.auth import get_user_model

User = get_user_model()


class Notification(models.Model):

    class NotificationType(models.TextChoices):
        EXPIRY_WARNING  = "EXPIRY_WARNING",  "Expiry Warning (30 days)"
        EXPIRY_CRITICAL = "EXPIRY_CRITICAL", "Expiry Critical (7 days)"
        EXPIRY_EXPIRED  = "EXPIRY_EXPIRED",  "Stock Expired"

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="notifications",
        verbose_name="User",
    )
    title = models.CharField(max_length=255, verbose_name="Title")
    message = models.TextField(verbose_name="Message")
    notification_type = models.CharField(
        max_length=20,
        choices=NotificationType.choices,
        verbose_name="Notification Type",
        db_index=True,
    )
    purchase_item = models.ForeignKey(
        "purchase.PurchaseItem",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="notifications",
        verbose_name="Purchase Item",
    )
    is_read = models.BooleanField(default=False, verbose_name="Read")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Notification"
        verbose_name_plural = "Notifications"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "is_read"]),
            models.Index(fields=["purchase_item", "notification_type"]),
        ]

    def __str__(self):
        return f"[{self.notification_type}] {self.title} → {self.user}"