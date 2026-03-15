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
        HALF_KG = 'half_kg', 'Half Kg'
        PACKET = 'packet', 'Packet'
        FORTY_KG = '40kg', '40 Kg'
        LITER = 'liter', 'Liter'
        BAG = 'bag', 'Bag'
        BOTTLE = 'bottle', 'Bottle'
        CAN_10LT = 'can_10lt', 'Can 10Lt'
        CAN_20LT = 'can_20lt', 'Can 20Lt'
        CAN_4LT = 'can_4lt', 'Can 4Lt'
        CAN_3LT = 'can_3lt', 'Can 3Lt'
        CAN_2LT = 'can_2lt', 'Can 2Lt'
        CAN_1LT = 'can_1lt', 'Can 1Lt'
        CAN = 'can', 'Can'

    product_name = models.CharField(max_length=255,unique=True)
    sku = models.CharField(max_length=100, unique=True, null=True, blank=True)
    product_category = models.CharField(max_length=20,choices=CategoryChoices.choices)
    unit_of_measure = models.CharField(max_length=20,choices=UnitOfMeasureChoices.choices)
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

    