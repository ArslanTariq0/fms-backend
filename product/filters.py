from django_filters import rest_framework as filters
from django.db.models import Q, Value, CharField
from django.db.models.functions import Concat
import django_filters

from product.models import Product


class ProductApiFilter(filters.FilterSet):
    # BASIC FIELD FILTERS
    product_name = filters.CharFilter(
        field_name='product_name',
        lookup_expr='icontains'
    )

    product_category = filters.CharFilter(
        field_name='product_category',
        lookup_expr='exact'
    )

    unit_of_measure = filters.CharFilter(
        field_name='unit_of_measure',
        lookup_expr='exact'
    )

    is_active = filters.BooleanFilter(
        field_name='is_active'
    )

    # PRICE FILTERS
    min_price = filters.NumberFilter(
        field_name='product_price',
        lookup_expr='gte'
    )
    max_price = filters.NumberFilter(
        field_name='product_price',
        lookup_expr='lte'
    )

    
    # ADVANCED SEARCH
    search = django_filters.CharFilter(
        method='filter_by_search',
        label='Search (name / category / unit)'
    )

    def filter_by_search(self, queryset, name, value):
        if not value:
            return queryset

        search_query = (
            Q(product_name__icontains=value) |
            Q(product_category__icontains=value) |
            Q(unit_of_measure__icontains=value)
        )

        return queryset.filter(search_query).distinct()

    class Meta:
        model = Product
        fields = [
            'product_category',
            'unit_of_measure',
            'is_active',
            'product_name',
        ]

class ProductInfoFilter(django_filters.FilterSet):
    product = django_filters.NumberFilter(field_name='id')
    inventory = django_filters.NumberFilter(method='filter_inventory')
    supplier = django_filters.NumberFilter(method='filter_supplier')

    class Meta:
        model = Product
        fields = ['product', 'inventory','supplier']

    def filter_inventory(self, queryset, name, value):
        # Just limit products; quantity logic stays in serializer
        return queryset

    def filter_supplier(self, queryset, name, value):
        return queryset
