from rest_framework import serializers
from expense.models import Expense, ExpenseAttachment, ExpenseCategory


class ExpenseCategorySerializer(serializers.ModelSerializer):

    class Meta:
        model = ExpenseCategory
        fields = ['id', 'name', 'description', 'is_active', 'created_at', 'updated_at']
        read_only_fields = ['id', 'created_at', 'updated_at']


class ExpenseAttachmentSerializer(serializers.ModelSerializer):

    class Meta:
        model = ExpenseAttachment
        fields = ['id', 'expense', 'file', 'label', 'created_at']
        read_only_fields = ['id', 'created_at']


class HistoryMixin:

    @staticmethod
    def log_expense_history(expense, user, action, old_instance=None):
        from history.models import ExpenseHistory
        ExpenseHistory.objects.create(
            expense=expense,
            performed_by=user,
            action=action,
            old_category=old_instance.category_id if old_instance else None,
            new_category=expense.category_id,
            old_title=old_instance.title if old_instance else None,
            new_title=expense.title,
            old_amount=float(old_instance.amount) if old_instance else None,
            new_amount=float(expense.amount),
            old_expense_date=old_instance.expense_date if old_instance else None,
            new_expense_date=expense.expense_date,
            old_payment_method=old_instance.payment_method if old_instance else None,
            new_payment_method=expense.payment_method,
            old_reference_number=old_instance.reference_number if old_instance else None,
            new_reference_number=expense.reference_number,
            old_notes=old_instance.notes if old_instance else None,
            new_notes=expense.notes,
            change_description=f"Expense {action.lower()}",
        )


class ExpenseSerializer(HistoryMixin, serializers.ModelSerializer):
    """List / create serializer — attachments are uploaded separately via ExpenseAttachment endpoint."""
    category_name = serializers.CharField(source='category.name', read_only=True)
    attachments = ExpenseAttachmentSerializer(many=True, read_only=True)

    class Meta:
        model = Expense
        fields = [
            'id',
            'category',
            'category_name',
            'title',
            'amount',
            'expense_date',
            'payment_method',
            'reference_number',
            'notes',
            'attachments',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'category_name', 'attachments', 'created_at', 'updated_at']

    def validate_category(self, value):
        if not value.is_active:
            raise serializers.ValidationError("Selected expense category is inactive.")
        return value

    def create(self, validated_data):
        user = self.context['request'].user if 'request' in self.context else None
        expense = super().create(validated_data)
        self.log_expense_history(expense, user, 'CREATED')
        return expense

    def update(self, instance, validated_data):
        # Capture old state before update
        old_category_id = instance.category_id
        old_title = instance.title
        old_amount = instance.amount
        old_expense_date = instance.expense_date
        old_payment_method = instance.payment_method
        old_reference_number = instance.reference_number
        old_notes = instance.notes

        expense = super().update(instance, validated_data)

        user = self.context['request'].user if 'request' in self.context else None

        # Build a lightweight snapshot object to pass to the logger
        class OldSnapshot:
            pass

        old = OldSnapshot()
        old.category_id = old_category_id
        old.title = old_title
        old.amount = old_amount
        old.expense_date = old_expense_date
        old.payment_method = old_payment_method
        old.reference_number = old_reference_number
        old.notes = old_notes

        self.log_expense_history(expense, user, 'UPDATED', old_instance=old)
        return expense


class ExpenseDetailSerializer(serializers.ModelSerializer):
    """Full detail view including attachments."""
    category_name = serializers.CharField(source='category.name', read_only=True)
    category_description = serializers.CharField(source='category.description', read_only=True)
    attachments = ExpenseAttachmentSerializer(many=True, read_only=True)
    attachment_count = serializers.SerializerMethodField()

    class Meta:
        model = Expense
        fields = [
            'id',
            'category',
            'category_name',
            'category_description',
            'title',
            'amount',
            'expense_date',
            'payment_method',
            'reference_number',
            'notes',
            'attachments',
            'attachment_count',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'id', 'category', 'category_name', 'category_description',
            'title', 'amount', 'expense_date', 'payment_method',
            'reference_number', 'notes', 'attachments', 'attachment_count',
            'created_at', 'updated_at',
        ]

    def get_attachment_count(self, obj):
        return obj.attachments.count()