from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework import status
from django.db.models import Sum, Count, F, Q, Avg, Max, Min, DecimalField, ExpressionWrapper
from django.db.models.functions import Coalesce
from django.utils import timezone
from datetime import timedelta, date
from decimal import Decimal

from adjustments.models import SaleReturn, SaleReturnItem
from sales.models import Sale, SaleItem, SalePayment
from purchase.models import Purchase, PurchaseItem, PurchasePayment
from product.models import Product
from inventory.models import Ledger, Inventory
from customer.models import Customer
from supplier.models import Supplier
from expense.models import Expense
from utils.helpers import get_net_profit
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
                'recent_purchases_data': self._get_recent_purchases_data(),
                'expense_data': self._get_expense_summary_data(),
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
        first_day_of_month = today.replace(day=1)
        first_day_of_year = today.replace(month=1, day=1)

        # Today's net sales (gross sales minus approved returns on today's sales)
        todays_gross = Sale.objects.filter(
            sale_date=today
        ).aggregate(total=Sum('total'))['total'] or Decimal('0')

        todays_returns = SaleReturn.objects.filter(
            status='APPROVED',
            original_sale__sale_date=today,
        ).aggregate(total=Sum('total'))['total'] or Decimal('0')

        todays_sales = todays_gross - todays_returns

        # Yesterday's net sales (gross sales minus approved returns on yesterday's sales)
        yesterdays_gross = Sale.objects.filter(
            sale_date=yesterday
        ).aggregate(total=Sum('total'))['total'] or Decimal('0')

        yesterdays_returns = SaleReturn.objects.filter(
            status='APPROVED',
            original_sale__sale_date=yesterday,
        ).aggregate(total=Sum('total'))['total'] or Decimal('0')

        yesterdays_sales = yesterdays_gross - yesterdays_returns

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
            entry_type__in=[
                Ledger.EntryType.PURCHASE,
                Ledger.EntryType.ADJ_INCREASE,
            ],
            remaining_quantity__gt=0,
        ).aggregate(
            total=Sum(F("remaining_quantity") * F("unit_price"))
        )["total"] or Decimal("0")

        # Pending payments (sales with PENDING or PARTIAL status)
        pending_payments = (
            Sale.objects
            .annotate(
                total_paid=Coalesce(Sum('payments__amount_paid'), Decimal('0')),
                remaining_amount=ExpressionWrapper(
                    F('total') - Coalesce(Sum('payments__amount_paid'), Decimal('0')),
                    output_field=DecimalField(max_digits=14, decimal_places=2)
                )
            )
            .filter(remaining_amount__gt=0)
            .aggregate(
                amount=Sum('remaining_amount'),
                count=Count('id')
            )
        )

        # ── Overall Net Profit (all time) ────────────────────────────────────
        overall_revenue = Sale.objects.aggregate(
            total=Sum('total')
        )['total'] or Decimal('0')

        sale_returns_total = SaleReturn.objects.filter(
            status='APPROVED'
        ).aggregate(total=Sum('total'))['total'] or Decimal('0')

        overall_revenue = overall_revenue - sale_returns_total

        overall_cogs_of_sale = Ledger.objects.filter(
            entry_type=Ledger.EntryType.SALE,
        ).aggregate(total=Sum("total_price"))["total"] or Decimal("0")

        overall_cogs_of_sale_return = Ledger.objects.filter(
            entry_type=Ledger.EntryType.SALE_RETURN,
        ).aggregate(total=Sum("total_price"))["total"] or Decimal("0")

        overall_cogs = overall_cogs_of_sale - overall_cogs_of_sale_return

        # Operating expenses (all time)
        overall_expenses = Expense.objects.aggregate(
            total=Sum('amount')
        )['total'] or Decimal('0')

        # Gross Profit − Operating Expenses = Net Profit
        overall_net_profit = overall_revenue - overall_cogs - overall_expenses

        # ── Current Year Net Profit ──────────────────────────────────────────
        current_year_profit = get_net_profit(first_day_of_year, today)

        # ── Last Month Net Profit ────────────────────────────────────────────
        if first_day_of_month.month == 1:
            last_month_start = first_day_of_month.replace(
                year=first_day_of_month.year - 1, month=12
            )
        else:
            last_month_start = first_day_of_month.replace(
                month=first_day_of_month.month - 1
            )
        last_month_end = first_day_of_month - timedelta(days=1)
        last_month_profit = get_net_profit(last_month_start, last_month_end)

        # ── Month-over-month change for current year card ────────────────────
        # Compare current year vs last year same period
        last_year_start = first_day_of_year.replace(year=first_day_of_year.year - 1)
        last_year_same_end = today.replace(year=today.year - 1)
        last_year_profit = get_net_profit(last_year_start, last_year_same_end)

        def calc_change(current, previous):
            if previous > 0:
                return float(((current - previous) / previous) * 100)
            return 100.0 if current > 0 else 0.0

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
            },
            'netProfitOverall': {
                'value': float(overall_net_profit),
                'revenue': float(overall_revenue),
                'cogs': float(overall_cogs),
                'expenses': float(overall_expenses),
            },
            'netProfitCurrentYear': {
                'value': float(current_year_profit),
                'year': today.year,
                'change': calc_change(current_year_profit, last_year_profit),
                'previousValue': float(last_year_profit),
            },
            'netProfitLastMonth': {
                'value': float(last_month_profit),
                'month': last_month_start.strftime('%B %Y'),
            },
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

        # Proportional discounted revenue per item: (quantity * price) * (sale__total / sale__subtotal)
        # Uses Coalesce to avoid division by zero on sales with subtotal = 0
        item_revenue = ExpressionWrapper(
            F('quantity') * F('price') * F('sale__total') / Coalesce(F('sale__subtotal'), 1),
            output_field=DecimalField(max_digits=14, decimal_places=2)
        )

        # Sales revenue per product (proportionally discounted)
        sales_qs = SaleItem.objects.filter(
            sale__sale_date__gte=first_day_of_month,
            sale__sale_date__lte=today
        ).values('product__product_name').annotate(
            total_revenue=Sum(item_revenue),
            total_quantity=Sum('quantity')
        )

        # Returned revenue per product (only APPROVED returns in the same period)
        return_item_revenue = ExpressionWrapper(
            F('quantity') * F('price') * F('sale_return__total') / Coalesce(F('sale_return__subtotal'), 1),
            output_field=DecimalField(max_digits=14, decimal_places=2)
        )
        returns_qs = SaleReturnItem.objects.filter(
            sale_return__status=SaleReturn.ReturnStatus.APPROVED,
            sale_return__return_date__gte=first_day_of_month,
            sale_return__return_date__lte=today
        ).values('product__product_name').annotate(
            returned_revenue=Sum(return_item_revenue),
            returned_quantity=Sum('quantity')
        )

        # Build a lookup of returned revenue/quantity by product name
        returns_map = {
            r['product__product_name']: {
                'revenue': r['returned_revenue'] or Decimal('0'),
                'quantity': r['returned_quantity'] or 0,
            }
            for r in returns_qs
        }

        # Combine: net revenue = sales revenue - returned revenue
        products = []
        for item in sales_qs:
            name = item['product__product_name']
            ret = returns_map.get(name, {'revenue': Decimal('0'), 'quantity': 0})
            net_revenue = float((item['total_revenue'] or Decimal('0')) - ret['revenue'])
            net_quantity = (item['total_quantity'] or 0) - ret['quantity']
            products.append({
                'name': name,
                'revenue': net_revenue,
                'quantity': net_quantity,
            })

        # Sort by net revenue descending and return top N
        products.sort(key=lambda x: x['revenue'], reverse=True)
        return products[:limit]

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

    def _get_expense_summary_data(self):
        """Expense KPIs and breakdowns — does not affect any existing calculations."""
        today = timezone.now().date()
        first_day_of_month = today.replace(day=1)
        first_day_of_year = today.replace(month=1, day=1)

        # Today's total expenses
        today_total = Expense.objects.filter(
            expense_date=today
        ).aggregate(total=Sum('amount'))['total'] or Decimal('0')

        # This month's total expenses
        month_total = Expense.objects.filter(
            expense_date__gte=first_day_of_month,
            expense_date__lte=today,
        ).aggregate(total=Sum('amount'))['total'] or Decimal('0')

        # This year's total expenses
        year_total = Expense.objects.filter(
            expense_date__gte=first_day_of_year,
            expense_date__lte=today,
        ).aggregate(total=Sum('amount'))['total'] or Decimal('0')

        # Top 5 expense categories this month
        top_categories = (
            Expense.objects
            .filter(expense_date__gte=first_day_of_month, expense_date__lte=today)
            .values('category__id', 'category__name')
            .annotate(total=Sum('amount'), count=Count('id'))
            .order_by('-total')[:5]
        )

        # Recent 5 expenses
        recent_expenses = (
            Expense.objects
            .select_related('category')
            .order_by('-expense_date', '-id')[:5]
        )

        return {
            'today_total': float(today_total),
            'month_total': float(month_total),
            'year_total': float(year_total),
            'top_categories_this_month': [
                {
                    'category_id': row['category__id'],
                    'category_name': row['category__name'],
                    'total': float(row['total']),
                    'count': row['count'],
                }
                for row in top_categories
            ],
            'recent_expenses': [
                {
                    'id': e.id,
                    'title': e.title,
                    'category': e.category.name,
                    'amount': float(e.amount),
                    'expense_date': e.expense_date.isoformat(),
                    'payment_method': e.payment_method,
                }
                for e in recent_expenses
            ],
        }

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


class ExpenseSummaryAPIView(APIView):
    """
    Separate endpoint for expense summary data.
    GET: Returns today/month/year totals, top categories, and recent expenses.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            view = DashboardAPIView()
            return Response(view._get_expense_summary_data(), status=status.HTTP_200_OK)
        except Exception as e:
            return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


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
