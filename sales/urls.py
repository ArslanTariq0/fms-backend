# sales/api/urls.py
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from sales.api.views import SaleViewSet,SalePaymentViewSet,SaleDetailViewSet
from sales.views import SaleInvoiceView

router = DefaultRouter()
router.register(r'sales', SaleViewSet, basename='sales'),
router.register('sale-payments', SalePaymentViewSet, basename='sale-payments')
router.register(r'sale-detail',SaleDetailViewSet,basename='sale-detail')

urlpatterns = [
    path('', include(router.urls)),
    path('sales/<int:pk>/invoice/', SaleInvoiceView.as_view(), name='sale-invoice'),
]