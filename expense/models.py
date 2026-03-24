from django.db import models
from utils.models import WithTimeStamps


class ExpenseCategory(WithTimeStamps):
    """
    Dynamically managed expense categories.
    Business users can create, update, and deactivate categories.
    Examples: Rent, Utilities, Salaries, Transport, Marketing, etc.
    """
    name = models.CharField(max_length=255, unique=True, verbose_name="Category Name")
    description = models.TextField(blank=True, verbose_name="Description")
    is_active = models.BooleanField(default=True, verbose_name="Active")

    class Meta:
        verbose_name = "Expense Category"
        verbose_name_plural = "Expense Categories"
        ordering = ['name']
        indexes = [
            models.Index(fields=['name']),
            models.Index(fields=['is_active']),
        ]

    def __str__(self):
        return self.name


class Expense(WithTimeStamps):
    """
    Individual expense record linked to a dynamic category.
    Supports multiple payment methods and optional file attachment.
    """

    class PaymentMethod(models.TextChoices):
        CASH = "CASH", "Cash"
        CHEQUE = "CHEQUE", "Cheque"
        CARD = "CARD", "Card"
        ONLINE = "ONLINE", "Online / Bank Transfer"
        OTHER = "OTHER", "Other"

    category = models.ForeignKey(
        ExpenseCategory,
        on_delete=models.PROTECT,
        related_name="expenses",
        verbose_name="Category",
    )
    title = models.CharField(max_length=255, verbose_name="Title")
    amount = models.DecimalField(max_digits=14, decimal_places=2, verbose_name="Amount")
    expense_date = models.DateField(verbose_name="Expense Date")
    payment_method = models.CharField(
        max_length=20,
        choices=PaymentMethod.choices,
        default=PaymentMethod.CASH,
        verbose_name="Payment Method",
    )
    reference_number = models.CharField(
        max_length=100,
        blank=True,
        verbose_name="Reference / Receipt No.",
    )
    notes = models.TextField(blank=True, verbose_name="Notes")

    class Meta:
        verbose_name = "Expense"
        verbose_name_plural = "Expenses"
        ordering = ['-expense_date', '-id']
        indexes = [
            models.Index(fields=['-expense_date', '-id']),
            models.Index(fields=['category', '-expense_date']),
            models.Index(fields=['payment_method']),
        ]

    def __str__(self):
        return f"{self.title} - {self.amount} ({self.expense_date})"


class ExpenseAttachment(WithTimeStamps):
    """
    One expense can carry multiple attachments:
    receipts, invoices, bank screenshots, approval letters, etc.
    """
    expense = models.ForeignKey(
        Expense,
        on_delete=models.CASCADE,
        related_name="attachments",
        verbose_name="Expense",
    )
    file = models.FileField(
        upload_to="expense_attachments/",
        verbose_name="File",
    )
    label = models.CharField(
        max_length=255,
        blank=True,
        verbose_name="Label",
        help_text="Optional description, e.g. 'Receipt', 'Invoice', 'Bank screenshot'",
    )

    class Meta:
        verbose_name = "Expense Attachment"
        verbose_name_plural = "Expense Attachments"
        ordering = ['-id']

    def __str__(self):
        return f"Attachment #{self.id} for Expense #{self.expense_id}"
