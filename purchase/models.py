# purchases/models.py
from django.db import models
from utils.models import WithTimeStamps
from product.models import Product
from supplier.models import Supplier


class Purchase(WithTimeStamps):
   
    supplier = models.ForeignKey(Supplier,on_delete=models.PROTECT,related_name='purchases',verbose_name="Supplier") 
    purchase_date = models.DateField(verbose_name="Purchase Date")
    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Purchase"
        verbose_name_plural = "Purchases"
        ordering = ['-id']

  

