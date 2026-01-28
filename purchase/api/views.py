from rest_framework import viewsets
from purchase.models import Purchase,PurchasePayment
from .serializers import PurchaseSerializer,PurchasePaymentSerializer,PurchaseDetailSerializer
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import OrderingFilter
from purchase.filters import PurchaseApiFilter


class PurchaseViewSet(viewsets.ModelViewSet):
    queryset = Purchase.objects.all().order_by('-id')
    filter_backends = [
        DjangoFilterBackend,
        OrderingFilter,
    ]
    serializer_class = PurchaseSerializer
    filterset_class = PurchaseApiFilter
    
class PurchasePaymentViewSet(viewsets.ModelViewSet):
    queryset = PurchasePayment.objects.all()
    serializer_class = PurchasePaymentSerializer
   
class PurchaseDetailViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Purchase.objects.all()
    serializer_class = PurchaseDetailSerializer