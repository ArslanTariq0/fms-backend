from rest_framework import serializers
from customer.models import Customer
from sales.api.serializers import SaleSerializer
from sales.models import Sale

class CustomerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Customer
        fields = "__all__"
        
class CustomerDetailSerializer(serializers.ModelSerializer):
    sales = serializers.SerializerMethodField()

    class Meta:
        model = Customer
        fields = [
            'id',
            'name',
            'phone',
            'address',
            'current_balance',
            'is_active',
            'sales',
            'created_at',
            'updated_at'
        ]

    def get_sales(self, obj):
        sales_qs = Sale.objects.filter(customer=obj).order_by('-created_at')
        return SaleSerializer(sales_qs, many=True).data