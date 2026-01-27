# core/api/urls.py
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from product.api.views import ProductModelViewSet,ProductInfoViewSet

router = DefaultRouter()
router.register(r'products', ProductModelViewSet, basename='product')
router.register(r'product-inventories', ProductInfoViewSet, basename='product-inventories')

urlpatterns = [
    path('', include(router.urls)),
]