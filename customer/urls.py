from django.urls import path, include
from rest_framework.routers import DefaultRouter
from customer.api.views import CustomerModelViewSet,CustomerdetailViewSet

router = DefaultRouter()
router.register(r'customer', CustomerModelViewSet, basename='customer')
router.register(r'customer-detail', CustomerdetailViewSet, basename='customers-detail')

urlpatterns = [
    path('', include(router.urls)),
]