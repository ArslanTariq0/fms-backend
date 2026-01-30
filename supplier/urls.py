from django.urls import path, include
from rest_framework.routers import DefaultRouter
from supplier.api.views import SupplierModelViewSet,SupplierdetailViewSet

router = DefaultRouter()
router.register(r'suppliers', SupplierModelViewSet, basename='supplier')
router.register(r'supplier-detail', SupplierdetailViewSet, basename='supplier-detail')

urlpatterns = [
    path('', include(router.urls)),
]