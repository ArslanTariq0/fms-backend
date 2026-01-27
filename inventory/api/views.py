from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from utils.pagination import NormalPagination
from inventory.models import Inventory
from inventory.api.serializers import InventorySerializer
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import OrderingFilter
from inventory.filters import InventoryApiFilter


class InventoryModelViewSet(viewsets.ModelViewSet):
    
    queryset = Inventory.objects.all()
    filter_backends = [
        DjangoFilterBackend,
        OrderingFilter,
    ]
    filterset_class = InventoryApiFilter

    serializer_class = InventorySerializer
