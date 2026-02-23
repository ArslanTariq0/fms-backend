# purchase/api/urls.py
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from purchase.api.views import PurchaseViewSet,PurchasePaymentViewSet,PurchaseDetailViewSet,PurchaseAttachmentViewSet

router = DefaultRouter()
router.register(r'purchase', PurchaseViewSet, basename='purchase')
router.register(r'purchase-payments', PurchasePaymentViewSet, basename='purchase-payment')
router.register(r'purchase-detail',PurchaseDetailViewSet,basename='purchase-detail')
router.register(r'purchase-attachments', PurchaseAttachmentViewSet, basename='purchase-attachment')

urlpatterns = [
    path('', include(router.urls)),
]