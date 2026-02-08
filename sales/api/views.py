from django.db import models
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.db.models import Prefetch, Sum
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import OrderingFilter

from sales.models import Sale, SalePayment, SaleItem
from .serializers import (
    SaleSerializer,
    SalePaymentSerializer,
    SaleDetailSerializer
)
from sales.filters import SaleApiFilter


class SaleViewSet(viewsets.ModelViewSet):
    """
    ViewSet for managing sales

    List: Get all sales with filtering and ordering
    Retrieve: Get specific sale details
    Create: Create new sale with automatic FIFO inventory consumption
    Update: Update sale and recalculate inventory
    Delete: Delete sale and restore inventory
    """

    serializer_class = SaleSerializer
    filter_backends = [DjangoFilterBackend, OrderingFilter]
    filterset_class = SaleApiFilter
    ordering_fields = [
        'id', 'sale_date', 'total', 'customer__name',
        'payment_status', 'created_at', 'updated_at'
    ]
    ordering = ['-id']

    def get_queryset(self):
        """Optimized queryset with prefetch for better performance"""
        queryset = Sale.objects.select_related(
            'customer',
            'inventory'
        ).prefetch_related(
            Prefetch(
                'items',
                queryset=SaleItem.objects.select_related('product')
            ),
            'payments'
        )
        return queryset

    def get_serializer_class(self):
        """Use detailed serializer for retrieve action"""
        if self.action == 'retrieve':
            return SaleDetailSerializer
        return SaleSerializer

    @action(detail=True, methods=['get'])
    def summary(self, request, pk=None):
        """
        Get sale summary with payment information
        GET /api/sales/{id}/summary/
        """
        sale = self.get_object()
        total_paid = sum(p.amount_paid for p in sale.payments.all())
        remaining = max(sale.total - total_paid, 0)

        return Response({
            'id': sale.id,
            'customer': sale.customer.name,
            'sale_date': sale.sale_date,
            'total': str(sale.total),
            'total_paid': str(total_paid),
            'remaining': str(remaining),
            'payment_status': sale.payment_status,
            'items_count': sale.items.count(),
            'payments_count': sale.payments.count()
        })

    @action(detail=False, methods=['get'])
    def statistics(self, request):
        """
        Get sales statistics
        GET /api/sales/statistics/
        """
        from django.db.models import Count, Avg
        from decimal import Decimal

        queryset = self.filter_queryset(self.get_queryset())

        stats = queryset.aggregate(
            total_count=Count('id'),
            total_revenue=Sum('total'),
            average_sale=Avg('total'),
            pending_count=Count('id', filter=models.Q(payment_status='PENDING')),
            partial_count=Count('id', filter=models.Q(payment_status='PARTIAL')),
            full_count=Count('id', filter=models.Q(payment_status='FULL'))
        )

        return Response({
            'total_sales': stats['total_count'] or 0,
            'total_revenue': str(stats['total_revenue'] or Decimal('0')),
            'average_sale_value': str(stats['average_sale'] or Decimal('0')),
            'payment_status_breakdown': {
                'pending': stats['pending_count'] or 0,
                'partial': stats['partial_count'] or 0,
                'full': stats['full_count'] or 0
            }
        })

    def destroy(self, request, *args, **kwargs):
        """
        Delete sale with inventory restoration
        """
        from rest_framework.exceptions import ValidationError
        from inventory.models import Ledger

        instance = self.get_object()

        # Check if sale has payments
        if instance.payments.exists():
            raise ValidationError({
                'detail': 'Cannot delete sale with existing payments. Please delete payments first.'
            })

        # Restore inventory before deletion
        try:
            sale_ledgers = Ledger.objects.filter(sale=instance)
            affected_products = set()

            for entry in sale_ledgers:
                qty_to_restore = abs(entry.quantity)
                affected_products.add(entry.product)

                # Restore to original batches
                batches = Ledger.objects.filter(
                    product=entry.product,
                    inventory=entry.inventory,
                    quantity__gt=0,
                    id__lte=entry.id
                ).order_by('id')

                for batch in batches:
                    if qty_to_restore <= 0:
                        break
                    batch.remaining_quantity += qty_to_restore
                    batch.save(update_fields=['remaining_quantity'])
                    qty_to_restore = 0

            # Delete ledger entries
            sale_ledgers.delete()

            # Recalculate product quantities
            from product.models import Product
            for product in affected_products:
                Ledger.recalculate_product_quantity(product)

        except Exception as e:
            raise ValidationError({
                'detail': f'Failed to restore inventory: {str(e)}'
            })

        # Delete the sale
        return super().destroy(request, *args, **kwargs)


class SalePaymentViewSet(viewsets.ModelViewSet):
    """
    ViewSet for managing sale payments

    Supports partial payments and automatic status updates
    """

    serializer_class = SalePaymentSerializer
    filter_backends = [DjangoFilterBackend, OrderingFilter]
    ordering_fields = ['id', 'payment_date', 'amount_paid', 'created_at']
    ordering = ['-payment_date', '-id']

    def get_queryset(self):
        """Optimized queryset with sale relationship"""
        return SalePayment.objects.select_related('sale', 'sale__customer')

    def perform_create(self, serializer):
        """Add custom logging or notifications after payment creation"""
        payment = serializer.save()
        # Add any post-creation logic here
        # e.g., send notification, log event, etc.

    @action(detail=False, methods=['get'], url_path='sale/(?P<sale_id>[^/.]+)')
    def by_sale(self, request, sale_id=None):
        """
        Get all payments for a specific sale
        GET /api/sale-payments/sale/{sale_id}/
        """
        payments = self.get_queryset().filter(sale_id=sale_id)
        serializer = self.get_serializer(payments, many=True)

        # Calculate totals
        total_paid = sum(p.amount_paid for p in payments)
        sale = payments.first().sale if payments.exists() else None
        remaining = sale.total - total_paid if sale else 0

        return Response({
            'payments': serializer.data,
            'summary': {
                'total_payments': len(payments),
                'total_paid': str(total_paid),
                'remaining': str(remaining)
            }
        })


class SaleDetailViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Read-only ViewSet for detailed sale information
    Use this for displaying complete sale details with items and payments
    """

    serializer_class = SaleDetailSerializer

    def get_queryset(self):
        """Fully optimized queryset for detail view"""
        return Sale.objects.select_related(
            'customer',
            'inventory'
        ).prefetch_related(
            Prefetch(
                'items',
                queryset=SaleItem.objects.select_related('product')
            ),
            'payments'
        ).order_by('-id')