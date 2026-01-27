from rest_framework import serializers
from history.models import SaleHistory,PurchaseHistory

class SaleHistorySerializer(serializers.ModelSerializer):
    performed_by_name = serializers.CharField(source='performed_by.get_full_name', read_only=True)
    
    class Meta:
        model = SaleHistory
        fields = [
            'id',
            'sale',
            'performed_by',
            'performed_by_name',
            'action',
            'old_customer',
            'new_customer',
            'old_inventory',
            'new_inventory',
            'old_sale_date',
            'new_sale_date',
            'old_payment_method',
            'new_payment_method',
            'old_payment_status',
            'new_payment_status',
            'old_subtotal',
            'new_subtotal',
            'old_discount',
            'new_discount',
            'old_total',
            'new_total',
            'old_items',
            'new_items',
            'change_description',
            'created_at'
        ]
        read_only_fields = fields

class PurchaseHistorySerializer(serializers.ModelSerializer):
    performed_by_name = serializers.CharField(source='performed_by.get_full_name', read_only=True)

    class Meta:
        model = PurchaseHistory
        fields = [
            'id',
            'purchase', 
            'performed_by', 
            'performed_by_name', 
            'action',
            'old_supplier', 
            'new_supplier',
            'old_inventory', 
            'new_inventory',
            'old_purchase_date', 
            'new_purchase_date',
            'old_payment_method', 
            'new_payment_method',
            'old_payment_status', 
            'new_payment_status',
            'old_subtotal', 
            'new_subtotal',
            'old_discount', 
            'new_discount',
            'old_total', 
            'new_total',
            'old_items', 
            'new_items',
            'change_description', 
            'created_at'
        ]
        read_only_fields = fields