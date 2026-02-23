from django.urls import path, include
from rest_framework.routers import DefaultRouter
from adjustments.api.views import (
    StockAdjustmentViewSet,
    PurchaseReturnViewSet,
    SaleReturnViewSet,
)

router = DefaultRouter()
router.register(r"stock-adjustments", StockAdjustmentViewSet, basename="stock-adjustment")
router.register(r"purchase-returns",  PurchaseReturnViewSet,  basename="purchase-return")
router.register(r"sale-returns",      SaleReturnViewSet,      basename="sale-return")

urlpatterns = [
    path("", include(router.urls)),
]