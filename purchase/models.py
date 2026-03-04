from django.db import models
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db.models import F
from utils.models import WithTimeStamps
from product.models import Product
from supplier.models import Supplier
from decimal import Decimal




class Purchase(WithTimeStamps):
    """
    Purchase transaction model representing supplier purchases
    """

    class PaymentStatus(models.TextChoices):
        FULL = "FULL", "Full Payment"
        PARTIAL = "PARTIAL", "Partial Payment"
        PENDING = "PENDING", "Pending Payment"

    supplier = models.ForeignKey(
        Supplier,
        on_delete=models.PROTECT,
        related_name='purchases',
        verbose_name="Supplier"
    )
    inventory = models.ForeignKey(
        "inventory.Inventory",
        on_delete=models.PROTECT,
        related_name='purchases',
        verbose_name="Inventory"
    )
    purchase_date = models.DateField(verbose_name="Purchase Date")
    payment_status = models.CharField(
        max_length=20,
        choices=PaymentStatus.choices,
        default=PaymentStatus.FULL,
        verbose_name="Payment Status"
    )
    subtotal = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
        verbose_name="Subtotal (before discount)"
    )
    discount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
        verbose_name="Discount Amount"
    )
    total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
        verbose_name="Total Amount (after discount)"
    )
    invoice_number = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        verbose_name="Invoice Number"
    )

    class Meta:
        verbose_name = "Purchase"
        verbose_name_plural = "Purchases"
        ordering = ['-id']
        indexes = [
            models.Index(fields=['-purchase_date', '-id']),
            models.Index(fields=['supplier', '-purchase_date']),
            models.Index(fields=['payment_status']),
        ]

    def __str__(self):
        return f"Purchase #{self.id} - {self.supplier.name} - Rs.{self.total}"

    def clean(self):
        """Validate purchase data"""
        super().clean()

        # Check if purchase has been consumed (sold)
        if self.pk:
            from inventory.models import Ledger
            if Ledger.objects.filter(
                    purchase=self,
                    remaining_quantity__lt=F('quantity')
            ).exists():
                raise ValidationError(
                    "This purchase cannot be modified because items from it have already been sold."
                )

        if self.discount and self.subtotal and self.discount > self.subtotal:
            raise ValidationError({
                'discount': 'Discount cannot be greater than subtotal.'
            })

        if self.total and self.total < 0:
            raise ValidationError({
                'total': 'Total amount cannot be negative.'
            })


class PurchaseAttachment(WithTimeStamps):
    """
    Attachments for Purchase (Invoices, Documents, Images, etc.)
    """

    purchase = models.ForeignKey(
        Purchase,
        on_delete=models.CASCADE,
        related_name='attachments'
    )

    file = models.FileField(
        upload_to='purchase_attachments/',
        verbose_name="Attachment File",
        null=True,
        blank=True
    )

    class Meta:
        verbose_name = "Purchase Attachment"
        verbose_name_plural = "Purchase Attachments"
        ordering = ['-id']

    def __str__(self):
        return f"Attachment for Purchase #{self.purchase_id}"
    

class PurchaseItem(models.Model):
    """
    Individual items in a purchase transaction
    """
    purchase = models.ForeignKey(
        Purchase,
        on_delete=models.CASCADE,
        related_name='items'
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name='purchase_items'
    )
    quantity = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
        verbose_name="Quantity Purchased"
    )
    price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        verbose_name="Price per Unit",
        null=True
    )
    expiry_date = models.DateField(
        null=True,
        blank=True,
        verbose_name="Expiry Date",
        help_text="Optional. Set this if the purchased stock has an expiry date."
    )

    class Meta:
        verbose_name = "Purchase Item"
        verbose_name_plural = "Purchase Items"
        indexes = [
            models.Index(fields=['purchase', 'product']),
        ]

    def __str__(self):
        return f"{self.product.product_name} x {self.quantity}"

    def clean(self):
        """Validate purchase item"""
        super().clean()

        if self.price and self.price <= 0:
            raise ValidationError({
                'price': 'Price must be greater than zero.'
            })


class PurchasePayment(WithTimeStamps):
    """
    Payment records for purchases (supports partial payments)
    """

    class PaymentMethod(models.TextChoices):
        CASH = "CASH", "Cash"
        CHEQUE = "CHEQUE", "Cheque"
        CARD = "CARD", "Card"
        ONLINE = "ONLINE", "Online / Bank Transfer"
        OTHER = "OTHER", "Other"

    purchase = models.ForeignKey(
        Purchase,
        on_delete=models.CASCADE,
        related_name='payments',
        verbose_name="Purchase"
    )
    payment_date = models.DateField(verbose_name="Payment Date")
    amount_paid = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        verbose_name="Amount Paid"
    )
    payment_method = models.CharField(
        max_length=20,
        choices=PaymentMethod.choices,
        default=PaymentMethod.CASH
    )

    class Meta:
        verbose_name = "Purchase Payment"
        verbose_name_plural = "Purchase Payments"
        ordering = ['-payment_date', '-id']
        indexes = [
            models.Index(fields=['purchase', '-payment_date']),
        ]

    def __str__(self):
        return f"Payment #{self.id} - Purchase #{self.purchase_id} - Rs.{self.amount_paid}"

    def clean(self):
        """Validate payment"""
        super().clean()
 

        if self.amount_paid:
            # Calculate total already paid (excluding current instance if updating)
            existing_payments = self.purchase.payments.exclude(pk=self.pk) if self.pk else self.purchase.payments.all()
            total_paid = sum(p.amount_paid for p in existing_payments)

            if (total_paid + self.amount_paid) > self.purchase.total:
                raise ValidationError({
                    'amount_paid': f'Total payments cannot exceed purchase total. '
                                   f'Already paid: Rs.{total_paid}, Purchase total: Rs.{self.purchase.total}'
                })

    def save(self, *args, **kwargs):
        """Validate before saving"""
        self.full_clean()
        super().save(*args, **kwargs)