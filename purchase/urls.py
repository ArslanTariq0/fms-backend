# core/api/urls.py
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from purchase.api.views import PurchaseModelViewSet

router = DefaultRouter()
router.register(r'purchase', PurchaseModelViewSet, basename='purchase')

urlpatterns = [
    path('', include(router.urls)),
]