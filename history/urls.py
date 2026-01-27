from rest_framework.routers import DefaultRouter
from django.urls import path, include
from history.api.views import SaleHistoryViewSet,PurchaseHistoryViewSet

router = DefaultRouter()
router.register(r'sale-history', SaleHistoryViewSet, basename='sale-history')
router.register(r'purchase-history', PurchaseHistoryViewSet, basename='purchase-history')

urlpatterns = [
    path('', include(router.urls)),
]
