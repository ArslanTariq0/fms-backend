from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from django.db.models import Prefetch

from adjustments.models import (
    StockAdjustment, StockAdjustmentItem,
    PurchaseReturn, PurchaseReturnItem,
    SaleReturn, SaleReturnItem,
)
from adjustments.api.serializers import (
    StockAdjustmentSerializer, StockAdjustmentDetailSerializer,
    PurchaseReturnSerializer, PurchaseReturnDetailSerializer,
    SaleReturnSerializer, SaleReturnDetailSerializer,
    PurchaseReturnPreviewSerializer,
    SaleReturnPreviewSerializer,
    StockAvailabilitySerializer,
)


# ============================================================
# STOCK ADJUSTMENT VIEWSET
# ============================================================

class StockAdjustmentViewSet(viewsets.ModelViewSet):
    """
    CRUD for stock adjustments (damage, theft, count correction, etc.)

    List   GET  /api/stock-adjustments/
    Create POST /api/stock-adjustments/
    Detail GET  /api/stock-adjustments/{id}/
    Delete DELETE /api/stock-adjustments/{id}/  ← only if no ledger impact needed

    Extra actions:
    GET /api/stock-adjustments/availability/?product_id=X&inventory_id=Y
    """

    http_method_names = ["get", "post", "head", "options"]  # no PUT/PATCH — adjustments are immutable
    ordering = ["-id"]

    def get_queryset(self):
        return StockAdjustment.objects.select_related(
            "inventory", "reference_purchase", "approved_by"
        ).prefetch_related(
            Prefetch("items", queryset=StockAdjustmentItem.objects.select_related("product"))
        )

    def get_serializer_class(self):
        if self.action == "retrieve":
            return StockAdjustmentDetailSerializer
        return StockAdjustmentSerializer

    def perform_create(self, serializer):
        request = self.request
        serializer.save(approved_by=request.user if request.user.is_authenticated else None)

    @action(detail=False, methods=["get"], url_path="availability")
    def availability(self, request):
        """
        Check current stock availability for a product in an inventory.
        GET /api/stock-adjustments/availability/?product_id=X&inventory_id=Y
        """
        serializer = StockAvailabilitySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        try:
            data = serializer.get_availability()
        except Exception as e:
            raise ValidationError({"detail": str(e)})
        return Response(data)


# ============================================================
# PURCHASE RETURN VIEWSET
# ============================================================

class PurchaseReturnViewSet(viewsets.ModelViewSet):
    """
    CRUD for purchase returns (debit notes — goods sent back to supplier).

    List   GET    /api/purchase-returns/
    Create POST   /api/purchase-returns/
    Detail GET    /api/purchase-returns/{id}/
    Update PATCH  /api/purchase-returns/{id}/status/   ← only status change

    Extra actions:
    GET /api/purchase-returns/preview/?purchase_id=X
    """

    http_method_names = ["get", "post", "patch", "head", "options"]
    ordering = ["-id"]

    def get_queryset(self):
        return PurchaseReturn.objects.select_related(
            "original_purchase", "supplier", "inventory"
        ).prefetch_related(
            Prefetch("items", queryset=PurchaseReturnItem.objects.select_related("product"))
        )

    def get_serializer_class(self):
        if self.action == "retrieve":
            return PurchaseReturnDetailSerializer
        return PurchaseReturnSerializer

    def partial_update(self, request, *args, **kwargs):
        """Only allow status updates after creation."""
        instance = self.get_object()
        allowed_fields = {"status", "notes", "debit_note_number"}
        invalid = set(request.data.keys()) - allowed_fields
        if invalid:
            raise ValidationError({
                "detail": f"Only {allowed_fields} can be updated after creation. "
                          f"Attempted to update: {invalid}"
            })
        serializer = self.get_serializer(instance, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    @action(detail=False, methods=["get"], url_path="preview")
    def preview(self, request):
        """
        Preview what can be returned from a purchase before creating the return.
        GET /api/purchase-returns/preview/?purchase_id=X
        """
        serializer = PurchaseReturnPreviewSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        try:
            data = serializer.get_preview()
        except Exception as e:
            raise ValidationError({"detail": str(e)})
        return Response(data)

    @action(detail=False, methods=["get"], url_path="by-purchase/(?P<purchase_id>[^/.]+)")
    def by_purchase(self, request, purchase_id=None):
        """
        Get all returns for a specific purchase.
        GET /api/purchase-returns/by-purchase/{purchase_id}/
        """
        returns = self.get_queryset().filter(original_purchase_id=purchase_id)
        serializer = self.get_serializer(returns, many=True)
        return Response(serializer.data)


# ============================================================
# SALE RETURN VIEWSET
# ============================================================

class SaleReturnViewSet(viewsets.ModelViewSet):
    """
    CRUD for sale returns (credit notes — goods returned by customer).

    List   GET    /api/sale-returns/
    Create POST   /api/sale-returns/
    Detail GET    /api/sale-returns/{id}/
    Update PATCH  /api/sale-returns/{id}/   ← only status/notes change

    Extra actions:
    GET /api/sale-returns/preview/?sale_id=X
    GET /api/sale-returns/by-sale/{sale_id}/
    """

    http_method_names = ["get", "post", "patch", "head", "options"]
    ordering = ["-id"]

    def get_queryset(self):
        return SaleReturn.objects.select_related(
            "original_sale", "customer", "inventory"
        ).prefetch_related(
            Prefetch("items", queryset=SaleReturnItem.objects.select_related("product"))
        )

    def get_serializer_class(self):
        if self.action == "retrieve":
            return SaleReturnDetailSerializer
        return SaleReturnSerializer

    def partial_update(self, request, *args, **kwargs):
        """Only allow status/notes updates after creation."""
        instance = self.get_object()
        allowed_fields = {"status", "notes", "credit_note_number"}
        invalid = set(request.data.keys()) - allowed_fields
        if invalid:
            raise ValidationError({
                "detail": f"Only {allowed_fields} can be updated after creation. "
                          f"Attempted to update: {invalid}"
            })
        serializer = self.get_serializer(instance, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    @action(detail=False, methods=["get"], url_path="preview")
    def preview(self, request):
        """
        Preview what can be returned from a sale before creating the return.
        GET /api/sale-returns/preview/?sale_id=X
        """
        serializer = SaleReturnPreviewSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        try:
            data = serializer.get_preview()
        except Exception as e:
            raise ValidationError({"detail": str(e)})
        return Response(data)

    @action(detail=False, methods=["get"], url_path="by-sale/(?P<sale_id>[^/.]+)")
    def by_sale(self, request, sale_id=None):
        """
        Get all returns for a specific sale.
        GET /api/sale-returns/by-sale/{sale_id}/
        """
        returns = self.get_queryset().filter(original_sale_id=sale_id)
        serializer = self.get_serializer(returns, many=True)
        return Response(serializer.data)