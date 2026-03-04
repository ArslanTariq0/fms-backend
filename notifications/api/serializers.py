from rest_framework import serializers
from notifications.models import Notification


class NotificationSerializer(serializers.ModelSerializer):
    purchase_item_product = serializers.CharField(
        source="purchase_item.product.product_name", read_only=True
    )
    expiry_date = serializers.DateField(
        source="purchase_item.expiry_date", read_only=True
    )

    class Meta:
        model = Notification
        fields = [
            "id",
            "title",
            "message",
            "notification_type",
            "purchase_item",
            "purchase_item_product",
            "expiry_date",
            "is_read",
            "created_at",
        ]
        read_only_fields = [
            "id", "title", "message", "notification_type",
            "purchase_item", "purchase_item_product", "expiry_date", "created_at",
        ]