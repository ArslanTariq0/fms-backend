from django.urls import path, include
from rest_framework.routers import DefaultRouter
from inventory.api.views import InventoryModelViewSet

router = DefaultRouter()
router.register(r'inventory', InventoryModelViewSet, basename='inventory')

urlpatterns = [
    path('', include(router.urls)),
]