from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from utils.pagination import NormalPagination
from customer.models import Customer
from customer.api.serializers import CustomerSerializer
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import OrderingFilter
from customer.filters import CustomerApiFilter



class CustomerModelViewSet(viewsets.ModelViewSet):
    
    queryset = Customer.objects.all()
    filter_backends = [
        DjangoFilterBackend,
        OrderingFilter,
    ]
    filterset_class = CustomerApiFilter
    serializer_class = CustomerSerializer
