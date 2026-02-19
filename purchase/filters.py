from django_filters import rest_framework as filters
from django.db.models import Q
from django.utils import timezone
from datetime import timedelta
from purchase.models import Purchase


# 🔥 Custom IN filters
class NumberInFilter(filters.BaseInFilter, filters.NumberFilter):
    pass

class CharInFilter(filters.BaseInFilter, filters.CharFilter):
    pass


class PurchaseApiFilter(filters.FilterSet):

    # ---------------------------
    # BASIC FK FILTERS (MULTIPLE)
    # ---------------------------
    supplier = NumberInFilter(field_name='supplier_id', lookup_expr='in')
    inventory = NumberInFilter(field_name='inventory_id', lookup_expr='in')
    product = NumberInFilter(field_name='items__product_id', lookup_expr='in')
    invoice_number = filters.CharFilter(
        field_name='invoice_number',
        lookup_expr='icontains',
        )

    # ---------------------------
    # PAYMENT FILTERS (MULTIPLE)
    # ---------------------------
    payment_method = CharInFilter(
        field_name='payments__payment_method',
        lookup_expr='in'
    )
    payment_status = CharInFilter(
        field_name='payment_status',
        lookup_expr='in'
    )

    # ---------------------------
    # DATE FILTERS
    # ---------------------------
    purchase_date = filters.DateFilter(
        field_name='purchase_date',
        lookup_expr='exact',
        label="Exact Purchase Date"
    )
    purchase_date_from = filters.DateFilter(
        field_name='purchase_date',
        lookup_expr='gte',
        label="Purchase Date From"
    )
    purchase_date_to = filters.DateFilter(
        field_name='purchase_date',
        lookup_expr='lte',
        label="Purchase Date To"
    )

    today = filters.BooleanFilter(method='filter_today', label="Today Purchases")
    this_week = filters.BooleanFilter(method='filter_this_week', label="This Week Purchases")
    this_month = filters.BooleanFilter(method='filter_this_month', label="This Month Purchases")

    # ---------------------------
    # AMOUNT FILTERS
    # ---------------------------
    min_total = filters.NumberFilter(field_name='total', lookup_expr='gte')
    max_total = filters.NumberFilter(field_name='total', lookup_expr='lte')
    min_subtotal = filters.NumberFilter(field_name='subtotal', lookup_expr='gte')
    max_subtotal = filters.NumberFilter(field_name='subtotal', lookup_expr='lte')

    # ---------------------------
    # GLOBAL SEARCH
    # ---------------------------
    search = filters.CharFilter(
        method='filter_by_search',
        label="Search (supplier / inventory)"
    )

    # ---------------------------
    # HELPER
    # ---------------------------
    def _is_true(self, value):
        return str(value).lower() in ['true', '1', 'yes']

    # ---------------------------
    # DATE SHORTCUT FILTERS
    # ---------------------------
    def filter_today(self, queryset, name, value):
        if not self._is_true(value):
            return queryset
        today = timezone.localdate()
        return queryset.filter(created_at__date=today)

    def filter_this_week(self, queryset, name, value):
        if not self._is_true(value):
            return queryset
        today = timezone.localdate()
        start_week = today - timedelta(days=today.weekday())
        end_week = start_week + timedelta(days=6)
        return queryset.filter(created_at__date__range=(start_week, end_week))

    def filter_this_month(self, queryset, name, value):
        if not self._is_true(value):
            return queryset
        today = timezone.localdate()
        return queryset.filter(
            created_at__year=today.year,
            created_at__month=today.month
        )

    # ---------------------------
    # SEARCH
    # ---------------------------
    def filter_by_search(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.filter(
            Q(supplier__name__icontains=value) |
            Q(inventory__inventory_name__icontains=value)
        )

    # 🔥 IMPORTANT: Prevent duplicates (because of items__product & payments)
    @property
    def qs(self):
        return super().qs.distinct()

    class Meta:
        model = Purchase
        fields = [
            'supplier', 'inventory', 'product',
            'payment_method', 'payment_status','invoice_number',
            'purchase_date', 'purchase_date_from', 'purchase_date_to',
            'today', 'this_week', 'this_month',
            'min_total', 'max_total', 'min_subtotal', 'max_subtotal',
        ]
