from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from utils.pagination import NormalPagination
from supplier.models import Supplier
from supplier.api.serializers import SupplierSerializer


class SupplierModelViewSet(viewsets.ModelViewSet):
    
    queryset = Supplier.objects.all()
    serializer_class = SupplierSerializer
