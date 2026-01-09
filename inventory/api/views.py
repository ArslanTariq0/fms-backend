from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from utils.pagination import NormalPagination
from inventory.models import Inventory
from inventory.api.serializers import InventorySerializer


class InventoryModelViewSet(viewsets.ModelViewSet):
    
    queryset = Inventory.objects.all()
    serializer_class = InventorySerializer
