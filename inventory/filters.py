from django_filters import rest_framework as filters
from django.db.models import Q
import django_filters

from inventory.models import Inventory


class InventoryApiFilter(filters.FilterSet):
    # BASIC FIELD FILTERS
    inventory_name = filters.CharFilter(
        field_name='inventory_name',
        lookup_expr='icontains'
    )

    location = filters.CharFilter(
        field_name='location',
        lookup_expr='icontains'
    )

    # GLOBAL SEARCH
    search = django_filters.CharFilter(
        method='filter_by_search',
        label='Search (name / location / description)'
    )

    def filter_by_search(self, queryset, name, value):
        if not value:
            return queryset

        return queryset.filter(
            Q(inventory_name__icontains=value) |
            Q(location__icontains=value) |
            Q(description__icontains=value)
        ).distinct()

    class Meta:
        model = Inventory
        fields = []
