from django.db import models
from utils.models import WithTimeStamps 


class Inventory(WithTimeStamps):

    inventory_name = models.CharField(max_length=255,verbose_name="inventory Name",null=False)
    location=models.CharField(max_length=255,blank=True)
    description = models.TextField(blank=True)
    
    class Meta:
        verbose_name = "inventory"
        verbose_name_plural = "inventory"
        ordering = ['-id']
