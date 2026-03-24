from django.contrib import admin
from django.urls import path, include
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
)
from django.conf.urls.static import static
from django.conf import settings


urlpatterns = [
    path('admin/', admin.site.urls),
    path("api/users/", include("users.urls")),
    path('api/token/', TokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('api/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),

    # Product Urls
    path('api/', include('product.urls')),

    # Supplier Urls
    path('api/', include('supplier.urls')), 

    #Inventory Urls
    path('api/', include('inventory.urls')),

    #Customer Urls
    path('api/', include('customer.urls')),

    #Purchase Urls
    path('api/', include('purchase.urls')),

    #Sales Urls
    path('api/', include('sales.urls')),

    #History Urls
    path('api/', include('history.urls')),
    path('api/', include('dashboard.urls')),
    path("api/", include("adjustments.urls")),

    # Notifications
    path("api/", include("notifications.urls")),

    # Expense
    path("api/", include("expense.urls")),

]+ static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
