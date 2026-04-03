from rest_framework import serializers
from history.models import SaleHistory, PurchaseHistory, ExpenseHistory

class SaleHistorySerializer(serializers.ModelSerializer):
    performed_by_name = serializers.CharField(source='performed_by.username', read_only=True)
    old_customer_name = serializers.SerializerMethodField()
    new_customer_name = serializers.SerializerMethodField()
    old_inventory_name = serializers.SerializerMethodField()
    new_inventory_name = serializers.SerializerMethodField()
    class Meta:
        model = SaleHistory
        fields = [
            'id',
            'sale',
            'performed_by',
            'performed_by_name',
            'action',
            'old_customer_name',
            'new_customer_name',
            'old_inventory_name',
            'new_inventory_name',
            'old_sale_date',
            'new_sale_date',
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
    def get_old_customer_name(self, obj):
        try:
            from customer.models import Customer
            return Customer.objects.filter(id=obj.old_customer).values_list('name', flat=True).first()
        except Exception:
            return None

    def get_new_customer_name(self, obj):
        try:
            from customer.models import Customer
            return Customer.objects.filter(id=obj.new_customer).values_list('name', flat=True).first()
        except Exception:
            return None

    def get_old_inventory_name(self, obj):
        try:
            from inventory.models import Inventory
            return Inventory.objects.filter(id=obj.old_inventory).values_list('inventory_name', flat=True).first()
        except Exception:
            return None

    def get_new_inventory_name(self, obj):
        try:
            from inventory.models import Inventory
            return Inventory.objects.filter(id=obj.new_inventory).values_list('inventory_name', flat=True).first()
        except Exception:
            return None

class PurchaseHistorySerializer(serializers.ModelSerializer):
    performed_by_name = serializers.CharField(source='performed_by.username', read_only=True)
    old_supplier_name = serializers.SerializerMethodField()
    new_supplier_name = serializers.SerializerMethodField()
    old_inventory_name = serializers.SerializerMethodField()
    new_inventory_name = serializers.SerializerMethodField()
    class Meta:
        model = PurchaseHistory
        fields = [
            'id',
            'purchase',
            'performed_by',
            'performed_by_name',
            'action',
            'old_supplier_name',
            'new_supplier_name',
            'old_inventory_name',
            'new_inventory_name',
            'old_purchase_date',
            'new_purchase_date',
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

    def get_old_supplier_name(self, obj):
        try:
            from supplier.models import Supplier
            return Supplier.objects.filter(id=obj.old_supplier).values_list('name', flat=True).first()
        except Exception:
            return None

    def get_new_supplier_name(self, obj):
        try:
            from supplier.models import Supplier
            return Supplier.objects.filter(id=obj.new_supplier).values_list('name', flat=True).first()
        except Exception:
            return None

    def get_old_inventory_name(self, obj):
        try:
            from inventory.models import Inventory
            return Inventory.objects.filter(id=obj.old_inventory).values_list('inventory_name', flat=True).first()
        except Exception:
            return None

    def get_new_inventory_name(self, obj):
        try:
            from inventory.models import Inventory
            return Inventory.objects.filter(id=obj.new_inventory).values_list('inventory_name', flat=True).first()
        except Exception:
            return None


class ExpenseHistorySerializer(serializers.ModelSerializer):
    performed_by_name = serializers.CharField(source='performed_by.username', read_only=True)
    old_category_name = serializers.SerializerMethodField()
    new_category_name = serializers.SerializerMethodField()

    class Meta:
        model = ExpenseHistory
        fields = [
            'id',
            'expense',
            'performed_by',
            'performed_by_name',
            'action',
            'old_category',
            'new_category',
            'old_category_name',
            'new_category_name',
            'old_title',
            'new_title',
            'old_amount',
            'new_amount',
            'old_expense_date',
            'new_expense_date',
            'old_payment_method',
            'new_payment_method',
            'old_reference_number',
            'new_reference_number',
            'old_notes',
            'new_notes',
            'change_description',
            'created_at',
        ]
        read_only_fields = fields

    def get_old_category_name(self, obj):
        try:
            from expense.models import ExpenseCategory
            return ExpenseCategory.objects.filter(id=obj.old_category).values_list('name', flat=True).first()
        except Exception:
            return None

    def get_new_category_name(self, obj):
        try:
            from expense.models import ExpenseCategory
            return ExpenseCategory.objects.filter(id=obj.new_category).values_list('name', flat=True).first()
        except Exception:
            return None