# core/api/views.py
from rest_framework import viewsets
from utils.pagination import NormalPagination
from product.models import Product
from .serializers import ProductSerializer, ProductInfoSerializer, ProductDetailSerializer
from product.filters import ProductApiFilter, ProductInfoFilter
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

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return ProductDetailSerializer
        return ProductSerializer


class ProductInfoViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Product.objects.all()
    filter_backends = [DjangoFilterBackend]
    filterset_class = ProductInfoFilter
    serializer_class = ProductInfoSerializer
