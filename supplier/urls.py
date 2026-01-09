from django.urls import path, include
from rest_framework.routers import DefaultRouter
from supplier.api.views import SupplierModelViewSet

router = DefaultRouter()
router.register(r'suppliers', SupplierModelViewSet, basename='supplier')

urlpatterns = [
    path('', include(router.urls)),
]