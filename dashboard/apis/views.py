from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework import status
from django.db.models import Sum, Count, F, Q, Avg, Max, Min,DecimalField,ExpressionWrapper
from django.db.models.functions import Coalesce
from django.utils import timezone
from datetime import timedelta, date
from decimal import Decimal
from sales.models import Sale, SaleItem, SalePayment
from purchase.models import Purchase, PurchaseItem, PurchasePayment
from product.models import Product
from inventory.models import Ledger, Inventory
from customer.models import Customer
from supplier.models import Supplier
from .serializers import (
    DashboardDataSerializer,
    RecentSaleSerializer,
    RecentPurchaseSerializer
)


class DashboardAPIView(APIView):
    """
    Main dashboard API endpoint that returns all dashboard data
    GET: Returns KPIs, charts, and recent activity data
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        """Get all dashboard data"""
        try:
            dashboard_data = {
                'kpi_data': self._get_kpi_data(),
                'sales_trend_data': self._get_sales_trend_data(),
                'top_products_data': self._get_top_products_data(),
                'monthly_comparison_data': self._get_monthly_comparison_data(),
                'recent_sales_data': self._get_recent_sales_data(),
                'recent_purchases_data': self._get_recent_purchases_data()
            }

            return Response(dashboard_data, status=status.HTTP_200_OK)

        except Exception as e:
            return Response(
                {'error': str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    def _get_kpi_data(self):
        """Calculate KPI metrics"""
        today = timezone.now().date()
        yesterday = today - timedelta(days=1)

        # Today's sales
        todays_sales = Sale.objects.filter(
            sale_date=today
        ).aggregate(total=Sum('total'))['total'] or Decimal('0')

        # Yesterday's sales for comparison
        yesterdays_sales = Sale.objects.filter(
            sale_date=yesterday
        ).aggregate(total=Sum('total'))['total'] or Decimal('0')

        # Calculate percentage change
        if yesterdays_sales > 0:
            change = ((todays_sales - yesterdays_sales) / yesterdays_sales) * 100
        else:
            change = 100 if todays_sales > 0 else 0

        # Low stock items (products with quantity less than 10)
        low_stock_count = Product.objects.filter(
            quantity__lt=10,
            is_active=True
        ).count()

        # Total inventory value (sum of all purchase ledger entries remaining quantity * unit price)
        inventory_value = Ledger.objects.filter(
            quantity__gt=0,  # Purchase entries only
            remaining_quantity__gt=0
        ).aggregate(
            total=Sum(F('remaining_quantity') * F('unit_price'))
        )['total'] or Decimal('0')

        # Pending payments (sales with PENDING or PARTIAL status)
        pending_payments = (
            Sale.objects
            .annotate(
                total_paid=Coalesce(Sum('payments__amount_paid'), 0),
                remaining_amount=ExpressionWrapper(
                    F('total') - Coalesce(Sum('payments__amount_paid'), 0),
                    output_field=DecimalField(max_digits=14, decimal_places=2)
                )
            )
            .filter(remaining_amount__gt=0)
            .aggregate(
                amount=Sum('remaining_amount'),
                count=Count('id')
            )
        )

        return {
            'todaysSales': {
                'value': float(todays_sales),
                'change': float(change),
                'previousValue': float(yesterdays_sales)
            },
            'lowStockItems': {
                'count': low_stock_count
            },
            'inventoryValue': {
                'value': float(inventory_value)
            },
            'pendingPayments': {
                'amount': float(pending_payments['amount'] or 0),
                'invoiceCount': pending_payments['count'] or 0
            }
        }

    def _get_sales_trend_data(self, days=30):
        """Get sales trend for the last N days"""
        today = timezone.now().date()
        start_date = today - timedelta(days=days - 1)

        # Get sales data grouped by date
        sales_by_date = Sale.objects.filter(
            sale_date__gte=start_date,
            sale_date__lte=today
        ).values('sale_date').annotate(
            total_sales=Sum('total')
        ).order_by('sale_date')

        # Create a dictionary for easy lookup
        sales_dict = {
            item['sale_date']: float(item['total_sales'])
            for item in sales_by_date
        }

        # Generate data for all days in range (fill missing days with 0)
        trend_data = []
        for i in range(days):
            current_date = start_date + timedelta(days=i)
            trend_data.append({
                'date': current_date.isoformat(),
                'sales': sales_dict.get(current_date, 0)
            })

        return trend_data

    def _get_top_products_data(self, limit=5):
        """Get top selling products by revenue for current month"""
        today = timezone.now().date()
        first_day_of_month = today.replace(day=1)

        # Get top products from sale items
        top_products = SaleItem.objects.filter(
            sale__sale_date__gte=first_day_of_month,
            sale__sale_date__lte=today
        ).values(
            'product__product_name'
        ).annotate(
            total_revenue=Sum(F('quantity') * F('price')),
            total_quantity=Sum('quantity')
        ).order_by('-total_revenue')[:limit]

        return [
            {
                'name': item['product__product_name'],
                'revenue': float(item['total_revenue']),
                'quantity': item['total_quantity']
            }
            for item in top_products
        ]

    def _get_monthly_comparison_data(self):
        """Compare current month vs previous month by category"""
        today = timezone.now().date()

        # Current month dates
        current_month_start = today.replace(day=1)
        current_month_end = today

        # Previous month dates
        if current_month_start.month == 1:
            previous_month_start = current_month_start.replace(year=current_month_start.year - 1, month=12)
        else:
            previous_month_start = current_month_start.replace(month=current_month_start.month - 1)

        previous_month_end = current_month_start - timedelta(days=1)

        # Get current month sales by category
        current_month_data = self._get_sales_by_category(
            current_month_start,
            current_month_end
        )

        # Get previous month sales by category
        previous_month_data = self._get_sales_by_category(
            previous_month_start,
            previous_month_end
        )

        return {
            'current': current_month_data,
            'previous': previous_month_data
        }

    def _get_sales_by_category(self, start_date, end_date):
        """Get sales grouped by product category"""
        category_sales = SaleItem.objects.filter(
            sale__sale_date__gte=start_date,
            sale__sale_date__lte=end_date
        ).values(
            'product__product_category'
        ).annotate(
            total=Sum(F('quantity') * F('price'))
        ).order_by('-total')

        return [
            {
                'category': item['product__product_category'].title() if item[
                    'product__product_category'] else 'Unknown',
                'value': float(item['total'] or 0)
            }
            for item in category_sales
        ]

    def _get_recent_sales_data(self, limit=5):
        """Get recent sales"""
        recent_sales = Sale.objects.select_related(
            'customer'
        ).prefetch_related(
            'items'
        ).order_by('-created_at')[:limit]

        return RecentSaleSerializer(recent_sales, many=True).data

    def _get_recent_purchases_data(self, limit=5):
        """Get recent purchases"""
        recent_purchases = Purchase.objects.select_related(
            'supplier'
        ).prefetch_related(
            'items'
        ).order_by('-created_at')[:limit]

        return RecentPurchaseSerializer(recent_purchases, many=True).data


class KPIDataAPIView(APIView):
    """
    Separate endpoint for KPI data only
    GET: Returns only KPI metrics
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        """Get KPI data"""
        try:
            view = DashboardAPIView()
            kpi_data = view._get_kpi_data()
            return Response(kpi_data, status=status.HTTP_200_OK)
        except Exception as e:
            return Response(
                {'error': str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class SalesTrendAPIView(APIView):
    """
    Separate endpoint for sales trend data
    GET: Returns sales trend data
    Query params: days (default: 30)
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        """Get sales trend data"""
        try:
            days = int(request.query_params.get('days', 30))
            # Limit days to reasonable range
            days = max(7, min(days, 365))

            view = DashboardAPIView()
            trend_data = view._get_sales_trend_data(days)
            return Response(trend_data, status=status.HTTP_200_OK)
        except Exception as e:
            return Response(
                {'error': str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class TopProductsAPIView(APIView):
    """
    Separate endpoint for top products data
    GET: Returns top selling products
    Query params: limit (default: 5)
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        """Get top products data"""
        try:
            limit = int(request.query_params.get('limit', 5))
            # Limit to reasonable range
            limit = max(1, min(limit, 20))

            view = DashboardAPIView()
            top_products = view._get_top_products_data(limit)
            return Response(top_products, status=status.HTTP_200_OK)
        except Exception as e:
            return Response(
                {'error': str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class MonthlyComparisonAPIView(APIView):
    """
    Separate endpoint for monthly comparison data
    GET: Returns monthly comparison by category
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        """Get monthly comparison data"""
        try:
            view = DashboardAPIView()
            comparison_data = view._get_monthly_comparison_data()
            return Response(comparison_data, status=status.HTTP_200_OK)
        except Exception as e:
            return Response(
                {'error': str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class RecentActivityAPIView(APIView):
    """
    Separate endpoint for recent activity (sales and purchases)
    GET: Returns recent sales and purchases
    Query params: limit (default: 5)
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        """Get recent activity data"""
        try:
            limit = int(request.query_params.get('limit', 5))
            # Limit to reasonable range
            limit = max(1, min(limit, 20))

            view = DashboardAPIView()
            activity_data = {
                'recent_sales': view._get_recent_sales_data(limit),
                'recent_purchases': view._get_recent_purchases_data(limit)
            }
            return Response(activity_data, status=status.HTTP_200_OK)
        except Exception as e:
            return Response(
                {'error': str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )