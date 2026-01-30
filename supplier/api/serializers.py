from rest_framework import serializers
from supplier.models import Supplier
from purchase.models import Purchase
from purchase.api.serializers import PurchaseSerializer  

class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = "__all__"
         

class SupplierDetailSerializer(serializers.ModelSerializer):
    purchases = serializers.SerializerMethodField()

    class Meta:
        model = Supplier
        fields = [
            'id',
            'name',
            'phone',  # if you have
            'address',  # if you have
            'is_active',
            'purchases',
            'created_at',
            'updated_at'
        ]

    def get_purchases(self, obj):
        purchases_qs = Purchase.objects.filter(supplier=obj).order_by('-created_at')
        return PurchaseSerializer(purchases_qs, many=True).data
