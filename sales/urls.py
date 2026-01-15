# core/api/urls.py
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from sales.api.views import SaleViewSet,SalePaymentViewSet
router = DefaultRouter()
router.register(r'sales', SaleViewSet, basename='sales'),
router.register('sale-payments', SalePaymentViewSet, basename='sale-payments')

urlpatterns = [
    path('', include(router.urls)),
]