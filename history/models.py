from django.db import models
from django.contrib.auth import get_user_model
from sales.models import Sale
from purchase.models import Purchase


User = get_user_model()

class SaleHistory(models.Model):
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name='history_logs')
    performed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='sale_edits')
    ACTION_CHOICES = (
        ('CREATED', 'Created'),
        ('UPDATED_FIELDS', 'Fields Updated'),
        ('ITEMS_UPDATED', 'Items Updated'),
    )
    action = models.CharField(max_length=25, choices=ACTION_CHOICES)

    old_customer = models.CharField(max_length=255, blank=True, null=True)
    new_customer = models.CharField(max_length=255, blank=True, null=True)
    old_inventory = models.CharField(max_length=255, blank=True, null=True)
    new_inventory = models.CharField(max_length=255, blank=True, null=True)
    old_sale_date = models.DateField(blank=True, null=True)
    new_sale_date = models.DateField(blank=True, null=True)
    old_payment_method = models.CharField(max_length=20, blank=True, null=True)
    new_payment_method = models.CharField(max_length=20, blank=True, null=True)
    old_payment_status = models.CharField(max_length=20, blank=True, null=True)
    new_payment_status = models.CharField(max_length=20, blank=True, null=True)
    old_subtotal = models.DecimalField(max_digits=14, decimal_places=2, blank=True, null=True)
    new_subtotal = models.DecimalField(max_digits=14, decimal_places=2, blank=True, null=True)
    old_discount = models.DecimalField(max_digits=14, decimal_places=2, blank=True, null=True)
    new_discount = models.DecimalField(max_digits=14, decimal_places=2, blank=True, null=True)
    old_total = models.DecimalField(max_digits=14, decimal_places=2, blank=True, null=True)
    new_total = models.DecimalField(max_digits=14, decimal_places=2, blank=True, null=True)

    old_items = models.JSONField(blank=True, null=True)
    new_items = models.JSONField(blank=True, null=True)

    change_description = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = "Sale History Log"
        verbose_name_plural = "Sale History Logs"

    def __str__(self):
        by = self.performed_by.get_full_name() if self.performed_by else "System"
        return f"{by} → {self.get_action_display()} ({self.created_at.strftime('%b %d, %I:%M %p')})"



class PurchaseHistory(models.Model):
    purchase = models.ForeignKey(Purchase, on_delete=models.CASCADE, related_name='history_logs')
    performed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='purchase_edits')

    ACTION_CHOICES = (
        ('CREATED', 'Created'),
        ('UPDATED_FIELDS', 'Fields Updated'),
        ('ITEMS_UPDATED', 'Items Updated'),
    )
    action = models.CharField(max_length=25, choices=ACTION_CHOICES)

    old_supplier = models.CharField(max_length=255, blank=True, null=True)
    new_supplier = models.CharField(max_length=255, blank=True, null=True)
    old_inventory = models.CharField(max_length=255, blank=True, null=True)
    new_inventory = models.CharField(max_length=255, blank=True, null=True)
    old_purchase_date = models.DateField(blank=True, null=True)
    new_purchase_date = models.DateField(blank=True, null=True)
    old_payment_method = models.CharField(max_length=20, blank=True, null=True)
    new_payment_method = models.CharField(max_length=20, blank=True, null=True)
    old_payment_status = models.CharField(max_length=20, blank=True, null=True)
    new_payment_status = models.CharField(max_length=20, blank=True, null=True)
    old_subtotal = models.DecimalField(max_digits=14, decimal_places=2, blank=True, null=True)
    new_subtotal = models.DecimalField(max_digits=14, decimal_places=2, blank=True, null=True)
    old_discount = models.DecimalField(max_digits=14, decimal_places=2, blank=True, null=True)
    new_discount = models.DecimalField(max_digits=14, decimal_places=2, blank=True, null=True)
    old_total = models.DecimalField(max_digits=14, decimal_places=2, blank=True, null=True)
    new_total = models.DecimalField(max_digits=14, decimal_places=2, blank=True, null=True)


    old_items = models.JSONField(blank=True, null=True)
    new_items = models.JSONField(blank=True, null=True)

    change_description = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = "Purchase History Log"
        verbose_name_plural = "Purchase History Logs"

    def __str__(self):
        by = self.performed_by.get_full_name() if self.performed_by else "System"
        return f"{by} → {self.get_action_display()} ({self.created_at.strftime('%b %d, %I:%M %p')})"
