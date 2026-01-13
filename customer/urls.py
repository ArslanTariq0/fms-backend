from django.urls import path, include
from rest_framework.routers import DefaultRouter
from customer.api.views import CustomerModelViewSet

router = DefaultRouter()
router.register(r'customer', CustomerModelViewSet, basename='customer')

urlpatterns = [
    path('', include(router.urls)),
]