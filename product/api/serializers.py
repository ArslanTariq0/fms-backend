# core/api/serializers.py
from rest_framework import serializers
from product.models import Product  # Adjust path if needed


class ProductSerializer(serializers.ModelSerializer):

    class Meta:
        model = Product
        fields = "__all__"
        