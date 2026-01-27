from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from utils.pagination import NormalPagination
from supplier.models import Supplier
from supplier.api.serializers import SupplierSerializer
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import OrderingFilter
from supplier.filters import SupplierApiFilter

class SupplierModelViewSet(viewsets.ModelViewSet):
    
    queryset = Supplier.objects.all()
    filter_backends = [
        DjangoFilterBackend,
        OrderingFilter,
    ]
    filterset_class = SupplierApiFilter
    serializer_class = SupplierSerializer
