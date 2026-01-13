# customers/models.py
from django.db import models
from utils.models import WithTimeStamps


class Customer(WithTimeStamps):

    name = models.CharField(max_length=255, verbose_name="Customer Name")
    phone = models.CharField(max_length=20,blank=True,verbose_name="Phone Number")
    address = models.TextField(blank=True)
    current_balance=models.CharField(max_length=39,blank=True)
    is_active = models.BooleanField(default=True)
    
    class Meta:
        verbose_name = "Customer"
        verbose_name_plural = "Customers"
        ordering = ['-id']
        