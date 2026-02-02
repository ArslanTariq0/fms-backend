from rest_framework import serializers
from decimal import Decimal
from django.utils import timezone
from datetime import timedelta
from django.db.models import Sum, Count, F, Q
from sales.models import Sale, SaleItem
from purchase.models import Purchase, PurchaseItem
from product.models import Product
from inventory.models import Ledger
from customer.models import Customer
from supplier.models import Supplier


class KPIDataSerializer(serializers.Serializer):
    """Serializer for KPI dashboard data"""
    todays_sales = serializers.DictField()
    low_stock_items = serializers.DictField()
    inventory_value = serializers.DictField()
    pending_payments = serializers.DictField()


class SalesTrendDataSerializer(serializers.Serializer):
    """Serializer for sales trend chart data"""
    date = serializers.DateField()
    sales = serializers.DecimalField(max_digits=14, decimal_places=2)


class TopProductSerializer(serializers.Serializer):
    """Serializer for top selling products"""
    name = serializers.CharField()
    revenue = serializers.DecimalField(max_digits=14, decimal_places=2)
    quantity = serializers.IntegerField()


class CategoryComparisonSerializer(serializers.Serializer):
    """Serializer for monthly category comparison"""
    category = serializers.CharField()
    value = serializers.DecimalField(max_digits=14, decimal_places=2)


class MonthlyComparisonSerializer(serializers.Serializer):
    """Serializer for monthly comparison data"""
    current = CategoryComparisonSerializer(many=True)
    previous = CategoryComparisonSerializer(many=True)


class RecentSaleSerializer(serializers.ModelSerializer):
    """Serializer for recent sales list"""
    customer = serializers.CharField(source='customer.name')
    amount = serializers.DecimalField(source='total', max_digits=14, decimal_places=2)
    status = serializers.CharField(source='payment_status')
    date = serializers.DateField(source='sale_date')
    items = serializers.SerializerMethodField()

    class Meta:
        model = Sale
        fields = ['id', 'customer', 'amount', 'status', 'date', 'items']

    def get_items(self, obj):
        return obj.items.count()


class RecentPurchaseSerializer(serializers.ModelSerializer):
    """Serializer for recent purchases list"""
    supplier = serializers.CharField(source='supplier.name')
    amount = serializers.DecimalField(source='total', max_digits=14, decimal_places=2)
    status = serializers.CharField(source='payment_status')
    date = serializers.DateField(source='purchase_date')
    items = serializers.SerializerMethodField()

    class Meta:
        model = Purchase
        fields = ['id', 'supplier', 'amount', 'status', 'date', 'items']

    def get_items(self, obj):
        return obj.items.count()


class DashboardDataSerializer(serializers.Serializer):
    """Main dashboard data serializer"""
    kpi_data = KPIDataSerializer()
    sales_trend_data = SalesTrendDataSerializer(many=True)
    top_products_data = TopProductSerializer(many=True)
    monthly_comparison_data = MonthlyComparisonSerializer()
    recent_sales_data = RecentSaleSerializer(many=True)
    recent_purchases_data = RecentPurchaseSerializer(many=True)