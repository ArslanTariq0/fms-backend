from django.db import models
from utils.models import WithTimeStamps 
from django.db import models
from decimal import Decimal
from django.db.models import Sum

class Inventory(WithTimeStamps):

    inventory_name = models.CharField(max_length=255,verbose_name="inventory Name",null=False)
    location=models.CharField(max_length=255,blank=True)
    description = models.TextField(blank=True)
    
    class Meta:
        verbose_name = "inventory"
        verbose_name_plural = "inventory"
        ordering = ['-id']

class Ledger(WithTimeStamps):
    inventory = models.ForeignKey("inventory.Inventory", on_delete=models.PROTECT)
    product = models.ForeignKey("product.Product", on_delete=models.PROTECT, related_name="stock_ledger")
    purchase = models.ForeignKey("purchase.Purchase", on_delete=models.CASCADE, null=True, blank=True, related_name="stock_entries")
    sale = models.ForeignKey("sales.Sale", on_delete=models.CASCADE, null=True, blank=True, related_name="stock_entries")
    quantity = models.IntegerField(help_text="Positive for purchase, negative for sale")
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    total_price = models.DecimalField(max_digits=14, decimal_places=2)
    remaining_quantity = models.IntegerField(help_text="Remaining quantity from this batch", default=0)

    # Points sale-entry back to the exact purchase batch it consumed from.
    # Only populated on sale entries (quantity < 0).
    # Enables precise stock restoration when a sale is updated or deleted.
    source_purchase_ledger = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='consumption_entries',
        help_text="For sale entries: the purchase batch this quantity was taken from"
    )

    class Meta:
        ordering = ['id']
        verbose_name = "Stock Ledger"
        verbose_name_plural = "Stock Ledger"
        indexes = [
            # Primary FIFO lookup: find available purchase batches for a product in an inventory
            models.Index(
                fields=['product', 'inventory', 'quantity', 'remaining_quantity'],
                name='idx_fifo_lookup'
            ),
            # Foreign key lookups (Django doesn't auto-index nullable FKs)
            models.Index(fields=['sale'], name='idx_ledger_sale'),
            models.Index(fields=['purchase'], name='idx_ledger_purchase'),
            # Product quantity recalculation query
            models.Index(fields=['product', 'quantity'], name='idx_product_qty_recalc'),
        ]

    def save(self, *args, **kwargs):
        # Auto-calculate total_price if not provided
        if not self.total_price:
            self.total_price = Decimal(str(abs(self.quantity))) * self.unit_price
        super().save(*args, **kwargs)
        # NOTE: product.quantity is NOT recalculated here.
        # Call Ledger.recalculate_product_quantity(product) explicitly
        # at the END of your transaction in the serializer (once per product).

    def delete(self, *args, **kwargs):
        product = self.product  # capture reference before row is deleted
        super().delete(*args, **kwargs)
        # Single deletion (e.g. admin) — safe to recalc here
        Ledger.recalculate_product_quantity(product)

    # ------------------------------------------------------------------
    # Static utility — call this ONCE per product at the end of a
    # transaction, not on every individual Ledger row save.
    # ------------------------------------------------------------------
    @staticmethod
    def recalculate_product_quantity(product):
        """
        Sums remaining_quantity across all purchase batches (quantity > 0)
        for the given product and writes the result to product.quantity.
        """
        total = Ledger.objects.filter(
            product=product,
            quantity__gt=0  # purchase entries only
        ).aggregate(total=Sum('remaining_quantity'))['total'] or 0

        product.quantity = total
        product.save(update_fields=['quantity'])

    def __str__(self):
        return f"{self.product.product_name} | {self.quantity} @ {self.unit_price}"
