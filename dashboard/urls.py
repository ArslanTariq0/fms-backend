from django.urls import path
from dashboard.apis.views import (
    DashboardAPIView,
    KPIDataAPIView,
    SalesTrendAPIView,
    TopProductsAPIView,
    MonthlyComparisonAPIView,
    RecentActivityAPIView,
    ExpenseSummaryAPIView,
)

urlpatterns = [
    # Main dashboard endpoint - returns all data
    path('dashboard/', DashboardAPIView.as_view(), name='dashboard'),

    # Individual component endpoints
    path('dashboard/kpi/', KPIDataAPIView.as_view(), name='dashboard-kpi'),
    path('dashboard/sales-trend/', SalesTrendAPIView.as_view(), name='dashboard-sales-trend'),
    path('dashboard/top-products/', TopProductsAPIView.as_view(), name='dashboard-top-products'),
    path('dashboard/monthly-comparison/', MonthlyComparisonAPIView.as_view(), name='dashboard-monthly-comparison'),
    path('dashboard/recent-activity/', RecentActivityAPIView.as_view(), name='dashboard-recent-activity'),
    path('dashboard/expenses/', ExpenseSummaryAPIView.as_view(), name='dashboard-expenses'),
]