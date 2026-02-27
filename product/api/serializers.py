# core/api/serializers.py
from rest_framework import serializers
from product.models import Product  # Adjust path if needed
from inventory.models import Ledger,Inventory
from django.db.models import Sum


class ProductSerializer(serializers.ModelSerializer):

    class Meta:
        model = Product
        fields = "__all__"
        

class ProductInfoSerializer(serializers.ModelSerializer):
    inventories = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            'id',
            'product_name',
            'product_category',
            'unit_of_measure',
            'inventories'
        ]

    def get_inventories(self, obj):
        request = self.context.get('request')
        inventory_id = request.query_params.get('inventory') if request else None
        supplier_id = request.query_params.get('supplier') if request else None

        ledger_qs = Ledger.objects.filter(product=obj,sale__id__isnull=True)

        if inventory_id:
            ledger_qs = ledger_qs.filter(inventory_id=inventory_id)

        if supplier_id:
            ledger_qs = ledger_qs.filter(purchase__supplier_id=supplier_id)

        ledger_data = (
            ledger_qs
            .values('inventory__id', 'inventory__inventory_name')
            .annotate(total_quantity=Sum('remaining_quantity'))
        )

        return [
            {
                'inventory_id': entry['inventory__id'],
                'inventory_name': entry['inventory__inventory_name'],
                'quantity': entry['total_quantity'] or 0
            }
            for entry in ledger_data
        ]
