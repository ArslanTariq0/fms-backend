from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.db.models import Prefetch, Sum, Q
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.filters import OrderingFilter

from purchase.models import Purchase, PurchasePayment, PurchaseItem,PurchaseAttachment
from .serializers import (
    PurchaseSerializer,
    PurchasePaymentSerializer,
    PurchaseDetailSerializer,
    PurchaseAttachmentSerializer
)
from purchase.filters import PurchaseApiFilter


class PurchaseViewSet(viewsets.ModelViewSet):
    """
    ViewSet for managing purchases

    List: Get all purchases with filtering and ordering
    Retrieve: Get specific purchase details
    Create: Create new purchase with automatic inventory ledger creation
    Update: Update purchase (only if not consumed by sales)
    Delete: Delete purchase and remove inventory
    """

    serializer_class = PurchaseSerializer
    filter_backends = [DjangoFilterBackend, OrderingFilter]
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    filterset_class = PurchaseApiFilter
    ordering_fields = [
        'id', 'purchase_date', 'total', 'supplier__name',
        'payment_status', 'created_at', 'updated_at'
    ]
    ordering = ['-id']

    def get_queryset(self):
        """Optimized queryset with prefetch for better performance"""
        queryset = Purchase.objects.select_related(
            'supplier',
            'inventory'
        ).prefetch_related(
            Prefetch(
                'items',
                queryset=PurchaseItem.objects.select_related('product')
            ),
            'payments'
        )
        return queryset

    def get_serializer_class(self):
        """Use detailed serializer for retrieve action"""
        if self.action == 'retrieve':
            return PurchaseDetailSerializer
        return PurchaseSerializer

    @action(detail=True, methods=['get'])
    def summary(self, request, pk=None):
        """
        Get purchase summary with payment information
        GET /api/purchase/{id}/summary/
        """
        purchase = self.get_object()
        total_paid = sum(p.amount_paid for p in purchase.payments.all())
        remaining = max(purchase.total - total_paid, 0)

        return Response({
            'id': purchase.id,
            'supplier': purchase.supplier.name,
            'purchase_date': purchase.purchase_date,
            'total': str(purchase.total),
            'total_paid': str(total_paid),
            'remaining': str(remaining),
            'payment_status': purchase.payment_status,
            'items_count': purchase.items.count(),
            'payments_count': purchase.payments.count()
        })

    @action(detail=False, methods=['get'])
    def statistics(self, request):
        """
        Get purchase statistics
        GET /api/purchase/statistics/
        """
        from django.db.models import Count, Avg
        from decimal import Decimal

        queryset = self.filter_queryset(self.get_queryset())

        stats = queryset.aggregate(
            total_count=Count('id'),
            total_amount=Sum('total'),
            average_purchase=Avg('total'),
            pending_count=Count('id', filter=Q(payment_status='PENDING')),
            partial_count=Count('id', filter=Q(payment_status='PARTIAL')),
            full_count=Count('id', filter=Q(payment_status='FULL'))
        )

        return Response({
            'total_purchases': stats['total_count'] or 0,
            'total_amount': str(stats['total_amount'] or Decimal('0')),
            'average_purchase_value': str(stats['average_purchase'] or Decimal('0')),
            'payment_status_breakdown': {
                'pending': stats['pending_count'] or 0,
                'partial': stats['partial_count'] or 0,
                'full': stats['full_count'] or 0
            }
        })

    @action(detail=True, methods=['get'])
    def can_update(self, request, pk=None):
        """
        Check if purchase can be updated (not consumed by sales)
        GET /api/purchase/{id}/can_update/
        """
        from inventory.models import Ledger
        from django.db.models import F

        purchase = self.get_object()

        consumed = Ledger.objects.filter(
            purchase=purchase,
            remaining_quantity__lt=F('quantity')
        ).exists()

        return Response({
            'can_update': not consumed,
            'reason': 'Stock has been sold' if consumed else 'Can be updated'
        })

    def destroy(self, request, *args, **kwargs):
        """
        Delete purchase with inventory removal
        """
        from rest_framework.exceptions import ValidationError
        from inventory.models import Ledger
        from django.db.models import F

        instance = self.get_object()

        # Check if purchase has payments
        if instance.payments.exists():
            raise ValidationError({
                'detail': 'Cannot delete purchase with existing payments. Please delete payments first.'
            })

        # Check if stock has been consumed
        if Ledger.objects.filter(
                purchase=instance,
                remaining_quantity__lt=F('quantity')
        ).exists():
            raise ValidationError({
                'detail': 'Cannot delete purchase because stock has been sold.'
            })

        # Remove ledger entries and recalculate quantities
        try:
            from product.models import Product

            ledger_entries = Ledger.objects.filter(purchase=instance)
            affected_products = set(entry.product for entry in ledger_entries)

            # Delete ledger entries
            ledger_entries.delete()

            # Recalculate product quantities
            for product in affected_products:
                Ledger.recalculate_product_quantity(product)

        except Exception as e:
            raise ValidationError({
                'detail': f'Failed to remove inventory: {str(e)}'
            })

        # Delete the purchase
        return super().destroy(request, *args, **kwargs)

class PurchaseAttachmentViewSet(viewsets.ModelViewSet):
    """
    API endpoint for managing purchase attachments
    """
    queryset = PurchaseAttachment.objects.all().order_by('-id')
    serializer_class = PurchaseAttachmentSerializer
     # Adjust permissions as needed

    def get_queryset(self):
        """
        Optionally filter attachments by purchase ID via query param:
        ?purchase=5
        """
        queryset = super().get_queryset()
        purchase_id = self.request.query_params.get('purchase')
        if purchase_id:
            queryset = queryset.filter(purchase_id=purchase_id)
        return queryset

class PurchasePaymentViewSet(viewsets.ModelViewSet):
    """
    ViewSet for managing purchase payments

    Supports partial payments and automatic status updates
    """

    serializer_class = PurchasePaymentSerializer
    filter_backends = [DjangoFilterBackend, OrderingFilter]
    ordering_fields = ['id', 'payment_date', 'amount_paid', 'created_at']
    ordering = ['-payment_date', '-id']

    def get_queryset(self):
        """Optimized queryset with purchase relationship"""
        return PurchasePayment.objects.select_related('purchase', 'purchase__supplier')

    def perform_create(self, serializer):
        """Add custom logging or notifications after payment creation"""
        payment = serializer.save()
        # Add any post-creation logic here
        # e.g., send notification, log event, etc.

    @action(detail=False, methods=['get'], url_path='purchase/(?P<purchase_id>[^/.]+)')
    def by_purchase(self, request, purchase_id=None):
        """
        Get all payments for a specific purchase
        GET /api/purchase-payments/purchase/{purchase_id}/
        """
        payments = self.get_queryset().filter(purchase_id=purchase_id)
        serializer = self.get_serializer(payments, many=True)

        # Calculate totals
        total_paid = sum(p.amount_paid for p in payments)
        purchase = payments.first().purchase if payments.exists() else None
        remaining = purchase.total - total_paid if purchase else 0

        return Response({
            'payments': serializer.data,
            'summary': {
                'total_payments': len(payments),
                'total_paid': str(total_paid),
                'remaining': str(remaining)
            }
        })


class PurchaseDetailViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Read-only ViewSet for detailed purchase information
    Use this for displaying complete purchase details with items and payments
    """

    serializer_class = PurchaseDetailSerializer

    def get_queryset(self):
        """Fully optimized queryset for detail view"""
        return Purchase.objects.select_related(
            'supplier',
            'inventory'
        ).prefetch_related(
            Prefetch(
                'items',
                queryset=PurchaseItem.objects.select_related('product')
            ),
            'payments'
        ).order_by('-id')