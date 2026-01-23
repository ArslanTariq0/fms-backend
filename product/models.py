from django.db import models
from utils.models import WithTimeStamps


class Product(WithTimeStamps):

    class CategoryChoices(models.TextChoices):
        FERTILIZER = 'fertilizer', 'Fertilizer'
        MEDICINE = 'medicine', 'Medicine'
        SEEDS = 'seeds', 'Seeds'

    class UnitOfMeasureChoices(models.TextChoices):
        GRAM = 'gram', 'Gram'
        KG = 'kg', 'Kg'
        HALFKG = 'halfkg', 'Half Kg'
        PACKET = 'packet', 'Packet'
        FORTYKG = '40kg', '40 Kg'
        LITER = 'liter', 'Liter'
        BAG = 'bag', 'Bag'
        BOTTLE = 'bottle', 'Bottle'

    product_name = models.CharField(max_length=255,unique=True)
    product_category = models.CharField(max_length=20,choices=CategoryChoices.choices)
    unit_of_measure = models.CharField(max_length=20,choices=UnitOfMeasureChoices.choices)
    product_price = models.DecimalField(max_digits=12,decimal_places=5)
    is_active = models.BooleanField(default=True)
    quantity = models.IntegerField(
        default=0,
        help_text="Total quantity of this product across all inventories"
    )


    class Meta:
        verbose_name = "Product"
        verbose_name_plural = "Products"
        ordering = ['-id']
    def __str__(self):
        return f"{self.product_name} ({self.get_product_category_display()})"

    