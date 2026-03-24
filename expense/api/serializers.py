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


class ExpenseSerializer(serializers.ModelSerializer):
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
