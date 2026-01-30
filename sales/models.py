from django.db import models
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from utils.models import WithTimeStamps
from product.models import Product
from customer.models import Customer 
from decimal import Decimal

class Sale(WithTimeStamps):
    class PaymentMethod(models.TextChoices):
        CASH       = "CASH","Cash"
        CHEQUE     = "CHEQUE","Cheque"
        ONLINE_APP = "ONLINE_APP","Online App / Bank Transfer"

    class PaymentStatus(models.TextChoices):
        FULL    = "FULL","Full Payment"
        PARTIAL = "PARTIAL","Partial Payment"
        PENDING = "PENDING","Pending Payment"

    customer = models.ForeignKey(Customer,on_delete=models.PROTECT,related_name='sales',verbose_name="Customer")
    inventory = models.ForeignKey("inventory.Inventory",on_delete=models.PROTECT,related_name="sales",verbose_name="Inventory")
    sale_date = models.DateField(verbose_name="Sale Date")
    payment_method = models.CharField(max_length=20,choices=PaymentMethod.choices,default=PaymentMethod.CASH,verbose_name="Payment Method")
    payment_status = models.CharField(max_length=20,choices=PaymentStatus.choices,default=PaymentStatus.FULL,verbose_name="Payment Status")
    subtotal = models.DecimalField(max_digits=14,decimal_places=2,default=0,verbose_name="Subtotal (before discount)")
    discount = models.DecimalField(max_digits=14,decimal_places=2,default=0,verbose_name="Discount Amount",help_text="Flat discount (PKR)")
    total = models.DecimalField(max_digits=14,decimal_places=2,default=0,verbose_name="Total Amount (after discount)")
    
    class Meta:
        verbose_name = "Sale"
        verbose_name_plural = "Sales"
        ordering = ['-id']



class SaleItem(models.Model):
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name='sale_items')
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)], verbose_name="Quantity Sold")
    price = models.DecimalField(max_digits=12, decimal_places=2, verbose_name=" Price per Unit",null=True)

    
    class Meta:
        verbose_name = "Sale Item"
        verbose_name_plural = "Sale Items"
    
        
class SalePayment(WithTimeStamps):

    class PaymentMethod(models.TextChoices):
        CASH = "CASH", "Cash"
        CHEQUE = "CHEQUE", "Cheque"
        ONLINE_APP = "ONLINE_APP", "Online App / Bank Transfer"

    class PaymentStatus(models.TextChoices):
        FULL    = "FULL","Full Payment"
        PARTIAL = "PARTIAL","Partial Payment"
        

    sale = models.ForeignKey('Sale', on_delete=models.CASCADE, related_name='payments', verbose_name="Sale")
    payment_date = models.DateField(verbose_name="Payment Date")
    amount_paid = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(0.01)], verbose_name="Amount Paid")
    remaining_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0, verbose_name="Remaining Amount")
    payment_status = models.CharField(max_length=20,choices=PaymentStatus.choices,default=PaymentStatus.FULL,verbose_name="Payment Status")
    payment_method = models.CharField(max_length=20, choices=PaymentMethod.choices, default=PaymentMethod.CASH)

    class Meta:
        verbose_name = "Sale Payment"
        verbose_name_plural = "Sale Payments"
        ordering = ['-id']

    def clean(self):
        if self.sale.payment_status == Sale.PaymentStatus.PENDING:
            raise ValidationError(
                "Cannot create payment because this sale is marked as pending."
            )
    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)