from django_filters import rest_framework as filters
from django.db.models import Q
import django_filters

from customer.models import Customer


class CustomerApiFilter(filters.FilterSet):
    # BASIC FIELD FILTERS
    name = filters.CharFilter(
        field_name='name',
        lookup_expr='icontains'
    )

    phone = filters.CharFilter(
        field_name='phone',
        lookup_expr='icontains'
    )

    address = filters.CharFilter(
        field_name='address',
        lookup_expr='icontains'
    )

    is_active = filters.BooleanFilter(
        field_name='is_active'
    )

    # GLOBAL SEARCH
    search = django_filters.CharFilter(
        method='filter_by_search',
        label='Search (name / phone / address)'
    )

    def filter_by_search(self, queryset, name, value):
        if not value:
            return queryset

        return queryset.filter(
            Q(name__icontains=value) |
            Q(phone__icontains=value) |
            Q(address__icontains=value)
        ).distinct()

    class Meta:
        model = Customer
        fields = [
            'is_active',
        ]
