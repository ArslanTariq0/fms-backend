from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from utils.pagination import NormalPagination
from customer.models import Customer
from customer.api.serializers import CustomerSerializer


class CustomerModelViewSet(viewsets.ModelViewSet):
    
    queryset = Customer.objects.all()
    serializer_class = CustomerSerializer
