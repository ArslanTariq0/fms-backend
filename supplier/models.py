from django.db import models
from utils.models import WithTimeStamps 


class Supplier(WithTimeStamps):

    name = models.CharField(max_length=255,verbose_name="Supplier Name")
    phone = models.CharField(max_length=20,blank=True,verbose_name="Phone Number")
    email = models.EmailField(blank=True,verbose_name="Email",)
    address = models.TextField(blank=True,verbose_name="Address")
    is_active = models.BooleanField(default=True,verbose_name="Active")

    class Meta:
        verbose_name = "Supplier"
        verbose_name_plural = "Suppliers"
        ordering = ['-id']
