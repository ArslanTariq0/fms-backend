from rest_framework import viewsets
from history.models import SaleHistory, PurchaseHistory, ExpenseHistory
from history.api.serializers import SaleHistorySerializer, PurchaseHistorySerializer, ExpenseHistorySerializer
from history.filters import SaleHistoryFilter, PurchaseHistoryFilter, ExpenseHistoryFilter
from django_filters.rest_framework import DjangoFilterBackend

class SaleHistoryViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = SaleHistorySerializer
    filter_backends = [DjangoFilterBackend]
    filterset_class = SaleHistoryFilter

    def get_queryset(self):
        queryset = SaleHistory.objects.all().order_by('-created_at')
        sale_id = self.request.query_params.get('sale_id')
        if sale_id:
            queryset = queryset.filter(sale_id=sale_id)
        return queryset

class PurchaseHistoryViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = PurchaseHistorySerializer
    filter_backends = [DjangoFilterBackend]
    filterset_class = PurchaseHistoryFilter

    def get_queryset(self):
        queryset = PurchaseHistory.objects.all().order_by('-created_at')
        purchase_id = self.request.query_params.get('purchase_id')
        if purchase_id:
            queryset = queryset.filter(purchase_id=purchase_id)
        return queryset

class ExpenseHistoryViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ExpenseHistorySerializer
    filter_backends = [DjangoFilterBackend]
    filterset_class = ExpenseHistoryFilter

    def get_queryset(self):
        queryset = ExpenseHistory.objects.all().order_by('-created_at')
        expense_id = self.request.query_params.get('expense_id')
        if expense_id:
            queryset = queryset.filter(expense_id=expense_id)
        return queryset