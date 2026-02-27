from django.db import models
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from utils.models import WithTimeStamps
from product.models import Product
from customer.models import Customer
from decimal import Decimal


class Sale(WithTimeStamps):
    """
    Sale transaction model representing customer purchases
    """

    class PaymentStatus(models.TextChoices):
        FULL = "FULL", "Full Payment"
        PARTIAL = "PARTIAL", "Partial Payment"
        PENDING = "PENDING", "Pending Payment"

    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        related_name='sales',
        verbose_name="Customer"
    )
    inventory = models.ForeignKey(
        "inventory.Inventory",
        on_delete=models.PROTECT,
        related_name="sales",
        verbose_name="Inventory"
    )
    sale_date = models.DateField(verbose_name="Sale Date")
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
        verbose_name="Discount Amount",
        help_text="Flat discount (PKR)"
    )
    total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
        verbose_name="Total Amount (after discount)"
    )

    class Meta:
        verbose_name = "Sale"
        verbose_name_plural = "Sales"
        ordering = ['-id']
        indexes = [
            models.Index(fields=['-sale_date', '-id']),
            models.Index(fields=['customer', '-sale_date']),
            models.Index(fields=['payment_status']),
        ]

    def __str__(self):
        return f"Sale #{self.id} - {self.customer.name} - Rs.{self.total}"

    def clean(self):
        """Validate sale data"""
        super().clean()

        if self.discount and self.subtotal and self.discount > self.subtotal:
            raise ValidationError({
                'discount': 'Discount cannot be greater than subtotal.'
            })

        if self.total and self.total < 0:
            raise ValidationError({
                'total': 'Total amount cannot be negative.'
            })


class SaleItem(models.Model):
    """
    Individual items in a sale transaction
    """
    sale = models.ForeignKey(
        Sale,
        on_delete=models.CASCADE,
        related_name='items'
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name='sale_items'
    )
    supplier = models.ForeignKey(
        "supplier.Supplier",
        on_delete=models.PROTECT,
        related_name='sale_items',
        null=True,
        blank=True,
        verbose_name="Supplier"
    )
    quantity = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
        verbose_name="Quantity Sold"
    )
    price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        verbose_name="Price per Unit",
        null=True
    )

    class Meta:
        verbose_name = "Sale Item"
        verbose_name_plural = "Sale Items"
        indexes = [
            models.Index(fields=['sale', 'product']),
        ]

    def __str__(self):
        return f"{self.product.product_name} x {self.quantity}"

    def clean(self):
        """Validate sale item"""
        super().clean()

        if self.price and self.price <= 0:
            raise ValidationError({
                'price': 'Price must be greater than zero.'
            })


class SalePayment(WithTimeStamps):
    """
    Payment records for sales (supports partial payments)
    """

    class PaymentMethod(models.TextChoices):
        CASH = "CASH", "Cash"
        CHEQUE = "CHEQUE", "Cheque"
        CARD = "CARD", "Card"
        ONLINE = "ONLINE", "Online / Bank Transfer"
        OTHER = "OTHER", "Other"

    sale = models.ForeignKey(
        'Sale',
        on_delete=models.CASCADE,
        related_name='payments',
        verbose_name="Sale"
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
        verbose_name = "Sale Payment"
        verbose_name_plural = "Sale Payments"
        ordering = ['-payment_date', '-id']
        indexes = [
            models.Index(fields=['sale', '-payment_date']),
        ]

    def __str__(self):
        return f"Payment #{self.id} - Sale #{self.sale_id} - Rs.{self.amount_paid}"

    def clean(self):
        """Validate payment"""
        super().clean()

        

        if self.amount_paid:
            # Calculate total already paid (excluding current instance if updating)
            existing_payments = self.sale.payments.exclude(pk=self.pk) if self.pk else self.sale.payments.all()
            total_paid = sum(p.amount_paid for p in existing_payments)

            if (total_paid + self.amount_paid) > self.sale.total:
                raise ValidationError({
                    'amount_paid': f'Total payments cannot exceed sale total. '
                                   f'Already paid: Rs.{total_paid}, Sale total: Rs.{self.sale.total}'
                })
