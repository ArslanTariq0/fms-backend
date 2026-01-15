from rest_framework import viewsets
from history.models import SaleHistory,PurchaseHistory
from history.api.serializers import SaleHistorySerializer,PurchaseHistorySerializer

class SaleHistoryViewSet(viewsets.ReadOnlyModelViewSet):
    
    serializer_class = SaleHistorySerializer
    

    def get_queryset(self):
        queryset = SaleHistory.objects.all().order_by('-created_at')
        sale_id = self.request.query_params.get('sale_id')
        if sale_id:
            queryset = queryset.filter(sale_id=sale_id)
        return queryset

class PurchaseHistoryViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = PurchaseHistorySerializer
 
    def get_queryset(self):
        queryset = PurchaseHistory.objects.all().order_by('-created_at')
        purchase_id = self.request.query_params.get('purchase_id')
        if purchase_id:
            queryset = queryset.filter(purchase_id=purchase_id)
        return queryset
