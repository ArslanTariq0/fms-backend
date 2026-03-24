from django.contrib import admin
from expense.models import Expense, ExpenseAttachment, ExpenseCategory


@admin.register(ExpenseCategory)
class ExpenseCategoryAdmin(admin.ModelAdmin):
    list_display = ['id', 'name', 'is_active', 'created_at']
    list_filter = ['is_active']
    search_fields = ['name']
    ordering = ['name']


class ExpenseAttachmentInline(admin.TabularInline):
    model = ExpenseAttachment
    extra = 0
    fields = ['file', 'label', 'created_at']
    readonly_fields = ['created_at']


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = ['id', 'title', 'category', 'amount', 'expense_date', 'payment_method']
    list_filter = ['category', 'payment_method', 'expense_date']
    search_fields = ['title', 'reference_number', 'notes']
    ordering = ['-expense_date', '-id']
    inlines = [ExpenseAttachmentInline]


@admin.register(ExpenseAttachment)
class ExpenseAttachmentAdmin(admin.ModelAdmin):
    list_display = ['id', 'expense', 'label', 'file', 'created_at']
    ordering = ['-id']
