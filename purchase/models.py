# purchases/models.py
from django.db import models
from django.core.validators import MinValueValidator
from utils.models import WithTimeStamps
from product.models import Product
from supplier.models import Supplier
from decimal import Decimal
from inventory.models import  Ledger
from django.core.exceptions import ValidationError
from django.db.models import F
class Purchase(WithTimeStamps):

    class PaymentMethod(models.TextChoices):
        CASH       = "CASH","Cash"
        CHEQUE     = "CHEQUE","Cheque"
        ONLINE_APP = "ONLINE_APP","Online App / Bank Transfer"

    class PaymentStatus(models.TextChoices):
        FULL    = "FULL","Full Payment"
        PARTIAL = "PARTIAL","Partial Payment"
        PENDING = "PENDING","Pending Payment"


    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name='purchases', verbose_name="Supplier")
    inventory = models.ForeignKey("inventory.Inventory", on_delete=models.PROTECT, related_name='purchases', verbose_name="Inventory")
    payment_method = models.CharField(max_length=20,choices=PaymentMethod.choices,default=PaymentMethod.CASH,verbose_name="Payment Method")
    payment_status = models.CharField(max_length=20,choices=PaymentStatus.choices,default=PaymentStatus.FULL,verbose_name="Payment Status")
    purchase_date = models.DateField(verbose_name="Purchase Date")
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=0, verbose_name="Subtotal (before discount)")
    discount = models.DecimalField(max_digits=14, decimal_places=2, default=0, verbose_name="Discount Amount")
    total = models.DecimalField(max_digits=14, decimal_places=2, default=0, verbose_name="Total Amount (after discount)")
    
    def clean(self):
            if self.pk and Ledger.objects.filter(
                purchase=self,
                remaining_quantity__lt=F('quantity')
            ).exists():
                raise ValidationError(
                    "This purchase cannot be modified because items from it have already been sold."
                )
    class Meta:
        verbose_name = "Purchase"
        verbose_name_plural = "Purchases"
        ordering = ['-id']


class PurchaseItem(models.Model):
    purchase = models.ForeignKey(Purchase, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name='purchase_items')
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)], verbose_name="Quantity Purchased")
    price = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="Price per Unit", null=True)

    class Meta:
        verbose_name = "Purchase Item"
        verbose_name_plural = "Purchase Items"



class PurchasePayment(WithTimeStamps):

    class PaymentMethod(models.TextChoices):
        CASH = "CASH", "Cash"
        CHEQUE = "CHEQUE", "Cheque"
        ONLINE_APP = "ONLINE_APP", "Online App / Bank Transfer"

    class PaymentStatus(models.TextChoices):
        FULL = "FULL", "Full Payment"
        PARTIAL = "PARTIAL", "Partial Payment"

    purchase = models.ForeignKey(Purchase,on_delete=models.CASCADE,related_name="payments",verbose_name="Purchase")
    payment_date = models.DateField(verbose_name="Payment Date")
    amount_paid = models.DecimalField(max_digits=14,decimal_places=2,validators=[MinValueValidator(0.01)],verbose_name="Amount Paid")
    remaining_amount = models.DecimalField(max_digits=14,decimal_places=2,default=0,verbose_name="Remaining Amount")
    payment_status = models.CharField(max_length=20,choices=PaymentStatus.choices,default=PaymentStatus.FULL,verbose_name="Payment Status")
    payment_method = models.CharField(max_length=20,choices=PaymentMethod.choices,default=PaymentMethod.CASH,verbose_name="Payment Method")

    class Meta:
        verbose_name = "Purchase Payment"
        verbose_name_plural = "Purchase Payments"
        ordering = ['-id']
    def clean(self):
        if self.purchase.payment_status == Purchase.PaymentStatus.PENDING:
            raise ValidationError(
                "Cannot create payment because this purchase is marked as pending."
            )
    def save(self, *args, **kwargs):
        self.full_clean()   # 🔥 THIS is what you were missing
        super().save(*args, **kwargs)
    
