from django.db import models
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db.models import Sum
from utils.models import WithTimeStamps
from product.models import Product


# ============================================================
# STOCK ADJUSTMENT
# ============================================================

class StockAdjustment(WithTimeStamps):
    """
    Handles inventory discrepancies — damages, theft, count corrections,
    purchase invoice corrections, expiry write-offs, etc.
    NOT a supplier return — no money movement, no supplier/customer involved.
    """

    class AdjustmentType(models.TextChoices):
        INCREASE = "INCREASE", "Stock Increase (Found / Received Extra)"
        DECREASE = "DECREASE", "Stock Decrease (Lost / Damaged / Written Off)"

    class AdjustmentReason(models.TextChoices):
        PURCHASE_CORRECTION = "PURCHASE_CORRECTION", "Purchase Invoice Correction"
        DAMAGE       = "DAMAGE",       "Damaged Goods"
        THEFT        = "THEFT",        "Theft / Shrinkage"
        EXPIRY       = "EXPIRY",       "Expired Goods"
        COUNT        = "COUNT",        "Physical Count Correction"
        OTHER        = "OTHER",        "Other"

    inventory = models.ForeignKey(
        "inventory.Inventory",
        on_delete=models.PROTECT,
        related_name="stock_adjustments",
        verbose_name="Inventory"
    )
    reference_purchase = models.ForeignKey(
        "purchase.Purchase",
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="adjustments",
        verbose_name="Reference Purchase",
        help_text="Link to purchase if this is a purchase correction"
    )
    adjustment_date = models.DateField(verbose_name="Adjustment Date")
    adjustment_type = models.CharField(
        max_length=20,
        choices=AdjustmentType.choices,
        verbose_name="Adjustment Type"
    )
    reason = models.CharField(
        max_length=50,
        choices=AdjustmentReason.choices,
        verbose_name="Reason"
    )
    notes = models.TextField(blank=True, verbose_name="Notes")
    reference_number = models.CharField(
        max_length=100, blank=True, null=True,
        verbose_name="Reference / Adjustment Number"
    )
    approved_by = models.ForeignKey(
        "auth.User",
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="approved_adjustments",
        verbose_name="Approved By"
    )

    class Meta:
        verbose_name = "Stock Adjustment"
        verbose_name_plural = "Stock Adjustments"
        ordering = ["-id"]
        indexes = [
            models.Index(fields=["inventory", "-adjustment_date"]),
            models.Index(fields=["adjustment_type"]),
            models.Index(fields=["reason"]),
        ]

    def __str__(self):
        return f"Adjustment #{self.id} — {self.get_adjustment_type_display()} — {self.adjustment_date}"


class StockAdjustmentItem(models.Model):
    """Individual product line in a stock adjustment."""

    adjustment = models.ForeignKey(
        StockAdjustment,
        on_delete=models.CASCADE,
        related_name="items"
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="adjustment_items"
    )
    system_quantity = models.PositiveIntegerField(
        verbose_name="System Quantity",
        help_text="Quantity recorded in system before this adjustment"
    )
    actual_quantity = models.PositiveIntegerField(
        verbose_name="Actual / Corrected Quantity",
        help_text="Physical count or corrected quantity"
    )
    difference = models.IntegerField(
        verbose_name="Difference",
        help_text="actual_quantity - system_quantity (auto-calculated)",
        default=0
    )
    unit_price = models.DecimalField(
        max_digits=12, decimal_places=2,
        validators=[MinValueValidator(0)],
        verbose_name="Unit Cost Price"
    )

    class Meta:
        verbose_name = "Adjustment Item"
        verbose_name_plural = "Adjustment Items"
        indexes = [
            models.Index(fields=["adjustment", "product"]),
        ]

    def save(self, *args, **kwargs):
        self.difference = self.actual_quantity - self.system_quantity
        super().save(*args, **kwargs)

    def __str__(self):
        sign = "+" if self.difference >= 0 else ""
        return f"{self.product.product_name} {sign}{self.difference}"


# ============================================================
# PURCHASE RETURN (DEBIT NOTE)
# ============================================================

class PurchaseReturn(WithTimeStamps):
    """
    Debit Note — goods returned to supplier.
    Reduces stock from the original purchase batch.
    Only unsold stock can be returned.
    """

    class ReturnStatus(models.TextChoices):
        PENDING  = "PENDING",  "Pending"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    class ReturnReason(models.TextChoices):
        DEFECTIVE      = "DEFECTIVE",      "Defective / Damaged"
        WRONG_ITEM     = "WRONG_ITEM",     "Wrong Item Received"
        EXCESS_STOCK   = "EXCESS_STOCK",   "Excess Stock"
        QUALITY_ISSUE  = "QUALITY_ISSUE",  "Quality Issue"
        PRICE_DISPUTE  = "PRICE_DISPUTE",  "Price Dispute"
        OTHER          = "OTHER",          "Other"

    original_purchase = models.ForeignKey(
        "purchase.Purchase",
        on_delete=models.PROTECT,
        related_name="returns",
        verbose_name="Original Purchase"
    )
    supplier = models.ForeignKey(
        "supplier.Supplier",
        on_delete=models.PROTECT,
        related_name="purchase_returns",
        verbose_name="Supplier"
    )
    inventory = models.ForeignKey(
        "inventory.Inventory",
        on_delete=models.PROTECT,
        related_name="purchase_returns",
        verbose_name="Inventory"
    )
    return_date = models.DateField(verbose_name="Return Date")
    reason = models.CharField(
        max_length=50,
        choices=ReturnReason.choices,
        default=ReturnReason.DEFECTIVE,
        verbose_name="Return Reason"
    )
    notes = models.TextField(blank=True, verbose_name="Notes")
    status = models.CharField(
        max_length=20,
        choices=ReturnStatus.choices,
        default=ReturnStatus.APPROVED,
        verbose_name="Status"
    )
    debit_note_number = models.CharField(
        max_length=100, blank=True, null=True,
        verbose_name="Debit Note Number"
    )
    subtotal = models.DecimalField(
        max_digits=14, decimal_places=2, default=0,
        validators=[MinValueValidator(0)]
    )
    total = models.DecimalField(
        max_digits=14, decimal_places=2, default=0,
        validators=[MinValueValidator(0)]
    )

    class Meta:
        verbose_name = "Purchase Return"
        verbose_name_plural = "Purchase Returns"
        ordering = ["-id"]
        indexes = [
            models.Index(fields=["original_purchase"]),
            models.Index(fields=["supplier", "-return_date"]),
            models.Index(fields=["status"]),
        ]

    def __str__(self):
        return f"Purchase Return #{self.id} → Purchase #{self.original_purchase_id}"


class PurchaseReturnItem(models.Model):
    """Individual product line in a purchase return."""

    purchase_return = models.ForeignKey(
        PurchaseReturn,
        on_delete=models.CASCADE,
        related_name="items"
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="purchase_return_items"
    )
    quantity = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
        verbose_name="Return Quantity"
    )
    price = models.DecimalField(
        max_digits=12, decimal_places=2,
        validators=[MinValueValidator(0)],
        verbose_name="Unit Price"
    )

    class Meta:
        verbose_name = "Purchase Return Item"
        verbose_name_plural = "Purchase Return Items"

    def __str__(self):
        return f"{self.product.product_name} x {self.quantity}"


# ============================================================
# SALE RETURN (CREDIT NOTE)
# ============================================================

class SaleReturn(WithTimeStamps):
    """
    Credit Note — goods returned by customer.
    Restores stock back to inventory using FIFO source tracking.
    """

    class ReturnStatus(models.TextChoices):
        PENDING  = "PENDING",  "Pending"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    class ReturnReason(models.TextChoices):
        DEFECTIVE     = "DEFECTIVE",     "Defective / Damaged"
        WRONG_ITEM    = "WRONG_ITEM",    "Wrong Item Delivered"
        NOT_NEEDED    = "NOT_NEEDED",    "No Longer Needed"
        QUALITY_ISSUE = "QUALITY_ISSUE", "Quality Issue"
        OTHER         = "OTHER",         "Other"

    original_sale = models.ForeignKey(
        "sales.Sale",
        on_delete=models.PROTECT,
        related_name="returns",
        verbose_name="Original Sale"
    )
    customer = models.ForeignKey(
        "customer.Customer",
        on_delete=models.PROTECT,
        related_name="sale_returns",
        verbose_name="Customer"
    )
    inventory = models.ForeignKey(
        "inventory.Inventory",
        on_delete=models.PROTECT,
        related_name="sale_returns",
        verbose_name="Inventory"
    )
    return_date = models.DateField(verbose_name="Return Date")
    reason = models.CharField(
        max_length=50,
        choices=ReturnReason.choices,
        default=ReturnReason.DEFECTIVE,
        verbose_name="Return Reason"
    )
    notes = models.TextField(blank=True, verbose_name="Notes")
    status = models.CharField(
        max_length=20,
        choices=ReturnStatus.choices,
        default=ReturnStatus.APPROVED,
        verbose_name="Status"
    )
    credit_note_number = models.CharField(
        max_length=100, blank=True, null=True,
        verbose_name="Credit Note Number"
    )
    subtotal = models.DecimalField(
        max_digits=14, decimal_places=2, default=0,
        validators=[MinValueValidator(0)]
    )
    total = models.DecimalField(
        max_digits=14, decimal_places=2, default=0,
        validators=[MinValueValidator(0)]
    )

    class Meta:
        verbose_name = "Sale Return"
        verbose_name_plural = "Sale Returns"
        ordering = ["-id"]
        indexes = [
            models.Index(fields=["original_sale"]),
            models.Index(fields=["customer", "-return_date"]),
            models.Index(fields=["status"]),
        ]

    def __str__(self):
        return f"Sale Return #{self.id} → Sale #{self.original_sale_id}"


class SaleReturnItem(models.Model):
    """Individual product line in a sale return."""

    sale_return = models.ForeignKey(
        SaleReturn,
        on_delete=models.CASCADE,
        related_name="items"
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="sale_return_items"
    )
    supplier = models.ForeignKey(
        "supplier.Supplier",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="sale_return_items",
        verbose_name="Supplier"
    )
    quantity = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
        verbose_name="Return Quantity"
    )
    price = models.DecimalField(
        max_digits=12, decimal_places=2,
        validators=[MinValueValidator(0)],
        verbose_name="Unit Price"
    )

    class Meta:
        verbose_name = "Sale Return Item"
        verbose_name_plural = "Sale Return Items"

    def __str__(self):
        return f"{self.product.product_name} x {self.quantity}"