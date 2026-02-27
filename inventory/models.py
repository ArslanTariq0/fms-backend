from django.db import models
from utils.models import WithTimeStamps 
from django.db import models
from decimal import Decimal
from django.db.models import Sum

class Inventory(WithTimeStamps):

    inventory_name = models.CharField(max_length=255,verbose_name="inventory Name",null=False)
    location=models.CharField(max_length=255,blank=False)
    description = models.TextField(blank=True)
    
    class Meta:
        verbose_name = "inventory"
        verbose_name_plural = "inventory"
        ordering = ['-id']

class Ledger(models.Model):
    """
    Single source of truth for ALL stock movements.

    entry_type eliminates all guesswork about what kind of entry this is.
    Never infer type from FK combinations — always use entry_type.

    Entry type reference:
    ┌─────────────────┬──────────┬──────────────┬────────────┬────────────────────────┐
    │ entry_type      │ quantity │ purchase_id  │ sale_id    │ adjustment_id          │
    ├─────────────────┼──────────┼──────────────┼────────────┼────────────────────────┤
    │ PURCHASE        │ +N       │ SET          │ NULL       │ NULL                   │
    │ SALE            │ −N       │ NULL         │ SET        │ NULL                   │
    │ PURCHASE_RETURN │ −N       │ SET          │ NULL       │ NULL                   │
    │ SALE_RETURN     │ +N       │ NULL         │ SET        │ NULL                   │
    │ ADJ_INCREASE    │ +N       │ NULL         │ NULL       │ SET                    │
    │ ADJ_DECREASE    │ −N       │ NULL         │ NULL       │ SET                    │
    └─────────────────┴──────────┴──────────────┴────────────┴────────────────────────┘

    remaining_quantity:
      - Meaningful ONLY on PURCHASE and ADJ_INCREASE entries (the "batches")
      - Always 0 on SALE, PURCHASE_RETURN, SALE_RETURN, ADJ_DECREASE entries

    unit_price:
      - Always stored at COST price (what we paid to acquire the goods)
      - NEVER the selling price — that lives on SaleItem.price only
    """

    class EntryType(models.TextChoices):
        PURCHASE        = "PURCHASE",        "Purchase Stock In"
        SALE            = "SALE",            "Sale Stock Out"
        PURCHASE_RETURN = "PURCHASE_RETURN", "Purchase Return Stock Out"
        SALE_RETURN     = "SALE_RETURN",     "Sale Return Stock In"
        ADJ_INCREASE    = "ADJ_INCREASE",    "Adjustment Stock In"
        ADJ_DECREASE    = "ADJ_DECREASE",    "Adjustment Stock Out"

    # ── Core fields ───────────────────────────────────────────
    inventory = models.ForeignKey(
        "inventory.Inventory",
        on_delete=models.PROTECT,
        related_name="ledger_entries",
    )
    product = models.ForeignKey(
        "product.Product",
        on_delete=models.PROTECT,
        related_name="stock_ledger",
    )
    supplier = models.ForeignKey(
        "supplier.Supplier",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ledger_entries',
        verbose_name="Supplier"
    )
    entry_type = models.CharField(
        max_length=20,
        choices=EntryType.choices,
        verbose_name="Entry Type",
        db_index=True,
        null=True,
    )

    # ── Transaction source FKs (only one is SET per entry) ────
    purchase = models.ForeignKey(
        "purchase.Purchase",
        on_delete=models.CASCADE,
        null=True, blank=True,
        related_name="stock_entries",
    )
    sale = models.ForeignKey(
        "sales.Sale",
        on_delete=models.CASCADE,
        null=True, blank=True,
        related_name="stock_entries",
    )
    adjustment = models.ForeignKey(
        "adjustments.StockAdjustment",   # ← NEW: links adjustment entries to their source
        on_delete=models.CASCADE,
        null=True, blank=True,
        related_name="stock_entries",
    )

    # ── FIFO tracking ─────────────────────────────────────────
    source_purchase_ledger = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="consumption_entries",
        help_text="For SALE entries: the exact purchase batch consumed from. "
                  "For SALE_RETURN entries: the batch to restore stock to.",
    )

    # ── Quantities & pricing (always at COST) ─────────────────
    quantity = models.IntegerField(
        help_text="Positive = stock in, Negative = stock out"
    )
    unit_price = models.DecimalField(
        max_digits=12, decimal_places=2,
        help_text="COST price per unit — never the selling price",
    )
    total_price = models.DecimalField(
        max_digits=14, decimal_places=2,
        help_text="unit_price × abs(quantity)",
    )
    remaining_quantity = models.IntegerField(
        default=0,
        help_text="Remaining unsold/unused stock from this batch. "
                  "Only meaningful on PURCHASE and ADJ_INCREASE entries.",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "Stock Ledger"
        verbose_name_plural = "Stock Ledger"
        indexes = [
            # FIFO lookup: find available purchase batches
            models.Index(
                fields=["product", "inventory", "entry_type", "remaining_quantity"],
                name="idx_fifo_lookup",
            ),
            # KPI queries
            models.Index(fields=["entry_type"],              name="idx_entry_type"),
            models.Index(fields=["sale"],                    name="idx_ledger_sale"),
            models.Index(fields=["purchase"],                name="idx_ledger_purchase"),
            models.Index(fields=["adjustment"],              name="idx_ledger_adjustment"),
            models.Index(fields=["product", "entry_type"],   name="idx_product_entry_type"),
        ]

    def save(self, *args, **kwargs):
        if not self.total_price:
            self.total_price = Decimal(str(abs(self.quantity))) * self.unit_price
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        product = self.product
        super().delete(*args, **kwargs)
        Ledger.recalculate_product_quantity(product)

    def __str__(self):
        sign = "+" if self.quantity >= 0 else ""
        return f"{self.entry_type} | {self.product.product_name} {sign}{self.quantity} @ {self.unit_price}"

    # ── Static helpers ────────────────────────────────────────

    @staticmethod
    def recalculate_product_quantity(product,supplier=None):
        """
        Recalculates product.quantity from ledger.
        Sums remaining_quantity across all INBOUND batches:
          - PURCHASE entries
          - ADJ_INCREASE entries  (previously missed when using purchase_id IS NOT NULL)
          - SALE_RETURN entries   (stock that came back from customers)
        """
        qunatity_added = Ledger.objects.filter(
            product=product,
            supplier=supplier,
            entry_type__in=[
                Ledger.EntryType.PURCHASE,
                Ledger.EntryType.ADJ_INCREASE,
                Ledger.EntryType.SALE_RETURN,
            ]
        ).aggregate(total=Sum("remaining_quantity"))["total"] or 0

        qunatity_subtracted = Ledger.objects.filter(
            product=product,
            supplier=supplier,
            entry_type__in=[
                Ledger.EntryType.SALE,
                Ledger.EntryType.ADJ_DECREASE,
                Ledger.EntryType.PURCHASE_RETURN,
            ],
        ).aggregate(total=Sum("remaining_quantity"))["total"] or 0

        total=qunatity_added-qunatity_subtracted

        product.quantity = total
        product.save(update_fields=["quantity"])

    @staticmethod
    def get_available_batches(product, inventory):
        """
        Returns FIFO-ordered queryset of batches with remaining stock.
        Used by sale consumption logic.
        """
        return Ledger.objects.filter(
            product=product,
            inventory=inventory,
            entry_type__in=[
                Ledger.EntryType.PURCHASE,
                Ledger.EntryType.ADJ_INCREASE,
                Ledger.EntryType.SALE_RETURN,
            ],
            remaining_quantity__gt=0,
        ).order_by("id")   # FIFO
