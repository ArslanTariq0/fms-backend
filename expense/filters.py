from django_filters import rest_framework as filters
from django.db.models import Q
from django.utils import timezone
from expense.models import Expense, ExpenseCategory


class CharInFilter(filters.BaseInFilter, filters.CharFilter):
    pass


class NumberInFilter(filters.BaseInFilter, filters.NumberFilter):
    pass


class ExpenseCategoryFilter(filters.FilterSet):
    search = filters.CharFilter(method='filter_by_search')
    is_active = filters.BooleanFilter(field_name='is_active')

    def filter_by_search(self, queryset, name, value):
        return queryset.filter(name__icontains=value)

    class Meta:
        model = ExpenseCategory
        fields = ['is_active']


class ExpenseFilter(filters.FilterSet):
    # Category filters
    category = NumberInFilter(field_name='category_id', lookup_expr='in')

    # Payment method filter
    payment_method = CharInFilter(field_name='payment_method', lookup_expr='in')

    # Date filters
    expense_date = filters.DateFilter(field_name='expense_date', lookup_expr='exact')
    expense_date_from = filters.DateFilter(field_name='expense_date', lookup_expr='gte')
    expense_date_to = filters.DateFilter(field_name='expense_date', lookup_expr='lte')

    # Shortcuts
    today = filters.BooleanFilter(method='filter_today')
    this_week = filters.BooleanFilter(method='filter_this_week')
    this_month = filters.BooleanFilter(method='filter_this_month')

    # Amount range filters
    min_amount = filters.NumberFilter(field_name='amount', lookup_expr='gte')
    max_amount = filters.NumberFilter(field_name='amount', lookup_expr='lte')

    # Global search
    search = filters.CharFilter(method='filter_by_search')

    def filter_today(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.filter(expense_date=timezone.localdate())

    def filter_this_week(self, queryset, name, value):
        if not value:
            return queryset
        today = timezone.localdate()
        start = today - timezone.timedelta(days=today.weekday())
        return queryset.filter(expense_date__gte=start, expense_date__lte=today)

    def filter_this_month(self, queryset, name, value):
        if not value:
            return queryset
        today = timezone.localdate()
        return queryset.filter(
            expense_date__year=today.year,
            expense_date__month=today.month,
        )

    def filter_by_search(self, queryset, name, value):
        return queryset.filter(
            Q(title__icontains=value) |
            Q(category__name__icontains=value) |
            Q(reference_number__icontains=value) |
            Q(notes__icontains=value)
        )

    @property
    def qs(self):
        return super().qs.distinct()

    class Meta:
        model = Expense
        fields = [
            'category', 'payment_method',
            'expense_date', 'expense_date_from', 'expense_date_to',
            'min_amount', 'max_amount',
        ]
