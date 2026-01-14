# sales/api/views.py
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from sales.models import Sale,SalePayment
from .serializers import SaleSerializer,SalePaymentSerializer


class SaleViewSet(viewsets.ModelViewSet):
    queryset = Sale.objects.select_related('customer').prefetch_related('items__product')
    serializer_class = SaleSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        return qs.order_by('-id')

class SalePaymentViewSet(viewsets.ModelViewSet):
    queryset = SalePayment.objects.select_related(
        'sale', 'customer', 'inventory'
    )
    serializer_class = SalePaymentSerializer