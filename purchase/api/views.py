# core/api/views.py
from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from utils.pagination import NormalPagination
from purchase.models import Purchase
from .serializers import PurchaseSerializer


class PurchaseModelViewSet(viewsets.ModelViewSet):
    
    queryset = Purchase.objects.all()
    serializer_class = PurchaseSerializer

    