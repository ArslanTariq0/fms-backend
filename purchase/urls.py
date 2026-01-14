# core/api/urls.py
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from purchase.api.views import PurchaseViewSet,PurchasePaymentViewSet

router = DefaultRouter()
router.register(r'purchase', PurchaseViewSet, basename='purchase')
router.register(r'purchase-payments', PurchasePaymentViewSet, basename='purchase-payment')

urlpatterns = [
    path('', include(router.urls)),
]