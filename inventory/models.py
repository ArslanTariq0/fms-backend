from django.db import models
from utils.models import WithTimeStamps 
from django.db import models
from decimal import Decimal

class Inventory(WithTimeStamps):

    inventory_name = models.CharField(max_length=255,verbose_name="inventory Name",null=False)
    location=models.CharField(max_length=255,blank=True)
    description = models.TextField(blank=True)
    
    class Meta:
        verbose_name = "inventory"
        verbose_name_plural = "inventory"
        ordering = ['-id']

class InventoryLedger(WithTimeStamps):

    class TransactionType(models.TextChoices):
        PURCHASE = "PURCHASE", "Purchase"
        SALE = "SALE", "Sale"

    product = models.ForeignKey(
        "product.Product",
        on_delete=models.PROTECT,
        related_name="stock_ledger"
    )

    purchase = models.ForeignKey(
        "purchase.Purchase",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="stock_entries"
    )

    sale = models.ForeignKey(
        "sales.Sale",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="stock_entries"
    )

    transaction_type = models.CharField(max_length=20,choices=TransactionType.choices)
    quantity = models.IntegerField(help_text="Positive for purchase, negative for sale")
    unit_price = models.DecimalField(max_digits=12,decimal_places=2)
    total_price = models.DecimalField(max_digits=14,decimal_places=2)
    remaining_quantity = models.IntegerField(help_text="Remaining quantity from this batch",default=0)

    class Meta:
        ordering = ['id']
        verbose_name = "Stock Ledger"
        verbose_name_plural = "Stock Ledger"

    def save(self, *args, **kwargs):
        if not self.total_price:
            self.total_price = Decimal(self.quantity) * self.unit_price
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.product.product_name} | {self.quantity} @ {self.unit_price}"
