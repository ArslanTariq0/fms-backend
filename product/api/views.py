# core/api/views.py
from rest_framework import viewsets
from utils.pagination import NormalPagination
from product.models import Product
from .serializers import ProductSerializer
from product.filters import ProductApiFilter
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import OrderingFilter



class ProductModelViewSet(viewsets.ModelViewSet):
    
    queryset = Product.objects.all()
    filter_backends = [
        DjangoFilterBackend,
        OrderingFilter,
    ]
    filterset_class = ProductApiFilter
    serializer_class = ProductSerializer

    