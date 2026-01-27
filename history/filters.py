import django_filters
from history.models import SaleHistory, PurchaseHistory


class SaleHistoryFilter(django_filters.FilterSet):
    sale = django_filters.NumberFilter(field_name='sale__id')

    class Meta:
        model = SaleHistory
        fields = ['sale']


class PurchaseHistoryFilter(django_filters.FilterSet):
    purchase = django_filters.NumberFilter(field_name='purchase__id')

    class Meta:
        model = PurchaseHistory
        fields = ['purchase']
