# sales/api/views.py
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from sales.models import Sale,SalePayment
from .serializers import SaleSerializer,SalePaymentSerializer,SaleDetailSerializer
from sales.filters import SaleApiFilter
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import OrderingFilter


class SaleViewSet(viewsets.ModelViewSet):
    queryset = Sale.objects.select_related('customer').prefetch_related('items__product')
    serializer_class = SaleSerializer
    filter_backends = [
        DjangoFilterBackend,
        OrderingFilter,
    ]
    filterset_class = SaleApiFilter

    def get_queryset(self):
        qs = super().get_queryset()
        return qs.order_by('-id')

class SalePaymentViewSet(viewsets.ModelViewSet):
    queryset = SalePayment.objects.select_related('sale')
    serializer_class = SalePaymentSerializer
    
class SaleDetailViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Sale.objects.all()
    serializer_class = SaleDetailSerializer