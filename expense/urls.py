from django.urls import path, include
from rest_framework.routers import DefaultRouter
from expense.api.views import ExpenseCategoryViewSet, ExpenseViewSet, ExpenseAttachmentViewSet

router = DefaultRouter()
router.register(r'expense-categories', ExpenseCategoryViewSet, basename='expense-categories')
router.register(r'expenses', ExpenseViewSet, basename='expenses')
router.register(r'expense-attachments', ExpenseAttachmentViewSet, basename='expense-attachments')

urlpatterns = [
    path('', include(router.urls)),
]
