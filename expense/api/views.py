from decimal import Decimal

from django.db.models import Sum, Count
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.response import Response

from expense.filters import ExpenseCategoryFilter, ExpenseFilter
from expense.models import Expense, ExpenseAttachment, ExpenseCategory
from expense.api.serializers import (
    ExpenseCategorySerializer,
    ExpenseSerializer,
    ExpenseDetailSerializer,
    ExpenseAttachmentSerializer,
)


class ExpenseCategoryViewSet(viewsets.ModelViewSet):
    """
    CRUD for expense categories.
    Business users create/manage categories dynamically (e.g. Rent, Utilities, Salaries).
    Deleting a category that has expenses is blocked — deactivate it instead.
    """
    serializer_class = ExpenseCategorySerializer
    filter_backends = [DjangoFilterBackend, OrderingFilter]
    filterset_class = ExpenseCategoryFilter
    ordering_fields = ['id', 'name', 'created_at']
    ordering = ['name']

    def get_queryset(self):
        return ExpenseCategory.objects.all()

    def destroy(self, request, *args, **kwargs):
        category = self.get_object()
        if category.expenses.exists():
            return Response(
                {
                    "detail": (
                        f"Cannot delete '{category.name}' because it has "
                        f"{category.expenses.count()} expense(s) linked to it. "
                        "Deactivate it instead."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        category.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ExpenseViewSet(viewsets.ModelViewSet):
    """
    Full CRUD for expense records.
    - List with filtering, ordering, and pagination.
    - Detail view includes all attachments.
    - Statistics action for dashboard summaries.
    - Safe delete: GET before DELETE shows what will be removed.
    """
    filter_backends = [DjangoFilterBackend, OrderingFilter]
    filterset_class = ExpenseFilter
    ordering_fields = ['id', 'expense_date', 'amount', 'title', 'category__name']
    ordering = ['-expense_date', '-id']

    def get_queryset(self):
        return Expense.objects.select_related('category').prefetch_related('attachments')

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return ExpenseDetailSerializer
        return ExpenseSerializer

    def destroy(self, request, *args, **kwargs):
        """
        Safe delete with a confirmation gate.
        - Without ?confirm=true → returns expense summary for the frontend confirm dialog.
        - With ?confirm=true → permanently deletes the expense and all its attachments.
        """
        expense = self.get_object()
        if request.query_params.get('confirm') != 'true':
            return Response(
                {
                    "detail": "Confirmation required to delete this expense.",
                    "expense": {
                        "id": expense.id,
                        "title": expense.title,
                        "amount": str(expense.amount),
                        "expense_date": str(expense.expense_date),
                        "category": expense.category.name,
                        "attachment_count": expense.attachments.count(),
                    },
                    "hint": "Re-send DELETE with ?confirm=true to permanently delete.",
                },
                status=status.HTTP_200_OK,
            )
        expense.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=['get'])
    def statistics(self, request):
        """
        Aggregated statistics that mirror the current list filters,
        so summary cards always stay in sync with what the user sees.
        """
        queryset = self.filter_queryset(self.get_queryset())
        stats = queryset.aggregate(
            total_count=Count('id'),
            total_amount=Sum('amount'),
        )

        by_category = (
            queryset
            .values('category__id', 'category__name')
            .annotate(total=Sum('amount'), count=Count('id'))
            .order_by('-total')
        )

        by_payment_method = (
            queryset
            .values('payment_method')
            .annotate(total=Sum('amount'), count=Count('id'))
            .order_by('-total')
        )

        return Response({
            'total_expenses': stats['total_count'] or 0,
            'total_amount': str(stats['total_amount'] or Decimal('0')),
            'by_category': [
                {
                    'category_id': row['category__id'],
                    'category_name': row['category__name'],
                    'total': str(row['total']),
                    'count': row['count'],
                }
                for row in by_category
            ],
            'by_payment_method': [
                {
                    'payment_method': row['payment_method'],
                    'total': str(row['total']),
                    'count': row['count'],
                }
                for row in by_payment_method
            ],
        })


class ExpenseAttachmentViewSet(viewsets.ModelViewSet):
    """
    Upload and delete attachments for an expense.
    Always scope by ?expense=<id> when listing.
    Supports uploading multiple files in one or separate requests.
    """
    serializer_class = ExpenseAttachmentSerializer
    http_method_names = ['get', 'post', 'delete', 'head', 'options']
    filter_backends = [DjangoFilterBackend]

    def get_queryset(self):
        qs = ExpenseAttachment.objects.select_related('expense')
        expense_id = self.request.query_params.get('expense')
        if expense_id:
            qs = qs.filter(expense_id=expense_id)
        return qs
