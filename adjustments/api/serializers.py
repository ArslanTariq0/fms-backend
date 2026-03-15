from rest_framework import serializers
from django.db import transaction
from django.db.models import Sum, F
from decimal import Decimal

from inventory.models import Ledger
from product.models import Product
from supplier.models import Supplier
from adjustments.models import (
    StockAdjustment, StockAdjustmentItem,
    PurchaseReturn, PurchaseReturnItem,
    SaleReturn, SaleReturnItem,
)


# ============================================================
# HELPERS
# ============================================================

def _get_available_stock(product, inventory):
    """Returns total remaining (unsold) stock for a product in an inventory."""
    return Ledger.objects.filter(
        product=product,
        inventory=inventory,
        entry_type=Ledger.EntryType.PURCHASE,
    ).aggregate(total=Sum("remaining_quantity"))["total"] or 0


def _get_available_stock_for_purchase(product, purchase):
    """Returns remaining (unsold) stock specifically from one purchase batch."""
    return Ledger.objects.filter(
        product=product,
        purchase=purchase,
        quantity__gt=0,
        remaining_quantity__gt=0
    ).aggregate(total=Sum("remaining_quantity"))["total"] or 0


def _already_returned_from_purchase(product, purchase, exclude_return=None):
    """Returns total qty already returned to supplier from a specific purchase."""
    qs = PurchaseReturnItem.objects.filter(
        purchase_return__original_purchase=purchase,
        purchase_return__status=PurchaseReturn.ReturnStatus.APPROVED,
        product=product,
    )
    if exclude_return:
        qs = qs.exclude(purchase_return=exclude_return)
    return qs.aggregate(total=Sum("quantity"))["total"] or 0


def _already_returned_from_sale(product, sale, exclude_return=None, supplier=None):
    """Returns total qty already returned by customer from a specific sale.
    When supplier is given, only counts returns for that supplier's stock.
    """
    qs = SaleReturnItem.objects.filter(
        sale_return__original_sale=sale,
        sale_return__status=SaleReturn.ReturnStatus.APPROVED,
        product=product,
    )
    if supplier is not None:
        qs = qs.filter(supplier=supplier)
    if exclude_return:
        qs = qs.exclude(sale_return=exclude_return)
    return qs.aggregate(total=Sum("quantity"))["total"] or 0


# ============================================================
# STOCK ADJUSTMENT SERIALIZERS
# ============================================================

class StockAdjustmentItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.product_name", read_only=True)
    current_stock = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = StockAdjustmentItem
        fields = [
            "id", "product", "product_name",
            "system_quantity", "actual_quantity", "difference",
            "unit_price", "current_stock",
        ]
        read_only_fields = ["id", "product_name", "difference", "current_stock"]

    def get_current_stock(self, obj):
        inventory = obj.adjustment.inventory
        return _get_available_stock(obj.product, inventory)

    def validate(self, attrs):
        if attrs.get("system_quantity") == attrs.get("actual_quantity"):
            raise serializers.ValidationError(
                "system_quantity and actual_quantity are the same — no adjustment needed."
            )
        return attrs


class StockAdjustmentSerializer(serializers.ModelSerializer):
    items = StockAdjustmentItemSerializer(many=True)
    inventory_name = serializers.CharField(source="inventory.inventory_name", read_only=True)

    class Meta:
        model = StockAdjustment
        fields = [
            "id", "inventory", "inventory_name",
            "reference_purchase", "adjustment_date",
            "adjustment_type", "reason", "notes",
            "reference_number", "approved_by",
            "items",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "inventory_name", "created_at", "updated_at"]

    def validate(self, attrs):
        items = attrs.get("items", [])
        if not items:
            raise serializers.ValidationError({"items": "At least one item is required."})
        return attrs

    @transaction.atomic
    def create(self, validated_data):  # StockAdjustmentSerializer
        items_data = validated_data.pop("items")
        adjustment = StockAdjustment.objects.create(**validated_data)
        inventory = adjustment.inventory
        errors = []

        for item_data in items_data:
            product = item_data["product"]
            system_qty = item_data["system_quantity"]
            actual_qty = item_data["actual_quantity"]
            unit_price = Decimal(str(item_data["unit_price"]))
            difference = actual_qty - system_qty

            if difference == 0:
                continue

            if difference < 0:
                # DECREASE — validate we have enough available stock
                qty_to_remove = abs(difference)
                available = Ledger.objects.filter(
                    product=product,
                    inventory=inventory,
                    entry_type__in=[
                        Ledger.EntryType.PURCHASE,
                        Ledger.EntryType.ADJ_INCREASE,
                        Ledger.EntryType.SALE_RETURN,
                    ],
                    remaining_quantity__gt=0,
                ).aggregate(total=Sum("remaining_quantity"))["total"] or 0

                if qty_to_remove > available:
                    sold = qty_to_remove - available
                    errors.append(
                        f"'{product.product_name}': Cannot decrease by {qty_to_remove}. "
                        f"Only {available} units available. "
                        f"{sold} unit(s) already sold — cannot remove non-existent stock."
                    )
                    continue

                # Remove from batches LIFO (most recent first for write-offs)
                batches = Ledger.objects.select_for_update().filter(
                    product=product,
                    inventory=inventory,
                    entry_type__in=[
                        Ledger.EntryType.PURCHASE,
                        Ledger.EntryType.ADJ_INCREASE,
                        Ledger.EntryType.SALE_RETURN,
                    ],
                    remaining_quantity__gt=0,
                ).order_by("-id")

                remaining = qty_to_remove
                for batch in batches:
                    if remaining <= 0:
                        break
                    remove = min(batch.remaining_quantity, remaining)
                    batch.remaining_quantity -= remove
                    batch.save(update_fields=["remaining_quantity"])
                    remaining -= remove

                Ledger.objects.create(
                    inventory=inventory,
                    product=product,
                    adjustment=adjustment,  # ← adjustment FK set
                    entry_type=Ledger.EntryType.ADJ_DECREASE,  # ← explicit
                    quantity=-qty_to_remove,
                    unit_price=unit_price,
                    total_price=unit_price * qty_to_remove,
                    remaining_quantity=0,
                )

            else:
                # INCREASE — add new stock batch
                Ledger.objects.create(
                    inventory=inventory,
                    product=product,
                    adjustment=adjustment,  # ← adjustment FK set
                    entry_type=Ledger.EntryType.ADJ_INCREASE,  # ← explicit
                    quantity=difference,
                    unit_price=unit_price,
                    total_price=unit_price * difference,
                    remaining_quantity=difference,  # available immediately
                )

            StockAdjustmentItem.objects.create(adjustment=adjustment, **item_data)
            Ledger.recalculate_product_quantity(product)

        if errors:
            raise serializers.ValidationError({"items": errors})

        return adjustment


class StockAdjustmentDetailSerializer(StockAdjustmentSerializer):
    """Read-only detailed view."""

    class Meta(StockAdjustmentSerializer.Meta):
        pass


# ============================================================
# PURCHASE RETURN SERIALIZERS
# ============================================================

class PurchaseReturnItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.product_name", read_only=True)
    sku = serializers.CharField(source="product.sku", read_only=True)
    max_returnable = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = PurchaseReturnItem
        fields = [
            "id", "product", "product_name", "sku",
            "quantity", "price", "max_returnable",
        ]
        read_only_fields = ["id", "product_name", "sku", "max_returnable"]

    def get_max_returnable(self, obj):
        available = _get_available_stock_for_purchase(
            obj.product, obj.purchase_return.original_purchase
        )
        already = _already_returned_from_purchase(
            obj.product,
            obj.purchase_return.original_purchase,
            exclude_return=obj.purchase_return
        )
        return max(available - already, 0)


class PurchaseReturnSerializer(serializers.ModelSerializer):
    items = PurchaseReturnItemSerializer(many=True)
    supplier_name  = serializers.CharField(source="supplier.name", read_only=True)
    inventory_name = serializers.CharField(source="inventory.inventory_name", read_only=True)
    purchase_info  = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = PurchaseReturn
        fields = [
            "id",
            "original_purchase", "purchase_info",
            "supplier", "supplier_name",
            "inventory", "inventory_name",
            "return_date", "reason", "notes",
            "status", "debit_note_number",
            "subtotal", "total",
            "items",
            "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "subtotal", "total",
            "supplier_name", "inventory_name", "purchase_info",
            "created_at", "updated_at",
        ]

    def get_purchase_info(self, obj):
        p = obj.original_purchase
        return {
            "id": p.id,
            "purchase_date": p.purchase_date,
            "total": str(p.total),
            "invoice_number": p.invoice_number,
        }

    def validate(self, attrs):
        items = attrs.get("items", [])
        if not items:
            raise serializers.ValidationError({"items": "At least one item is required."})

        original_purchase = attrs.get("original_purchase")
        inventory = attrs.get("inventory")

        if original_purchase and inventory:
            if original_purchase.inventory_id != inventory.id:
                raise serializers.ValidationError({
                    "inventory": "Inventory must match the original purchase inventory."
                })

        return attrs

    @transaction.atomic
    def create(self, validated_data):  # PurchaseReturnSerializer
        items_data = validated_data.pop("items")
        purchase_return = PurchaseReturn.objects.create(**validated_data)
        original_purchase = purchase_return.original_purchase
        inventory = purchase_return.inventory

        errors = []
        subtotal = Decimal("0")

        for item_data in items_data:
            product = item_data["product"]
            quantity = item_data["quantity"]
            price = Decimal(str(item_data["price"]))

            # Validate product is in original purchase
            if not original_purchase.items.filter(product=product).exists():
                errors.append(f"'{product.product_name}' was not in Purchase #{original_purchase.id}.")
                continue

            # Available = remaining in PURCHASE batches for this specific purchase
            available_in_batch = Ledger.objects.filter(
                purchase=original_purchase,
                product=product,
                entry_type=Ledger.EntryType.PURCHASE,  # ← explicit
                remaining_quantity__gt=0,
            ).aggregate(total=Sum("remaining_quantity"))["total"] or 0

            already_returned = PurchaseReturnItem.objects.filter(
                purchase_return__original_purchase=original_purchase,
                purchase_return__status=PurchaseReturn.ReturnStatus.APPROVED,
                product=product,
            ).exclude(purchase_return=purchase_return).aggregate(
                total=Sum("quantity")
            )["total"] or 0

            max_returnable = available_in_batch - already_returned

            if quantity > max_returnable:
                errors.append(
                    f"'{product.product_name}': Cannot return {quantity}. "
                    f"Max returnable: {max_returnable} "
                    f"(available: {available_in_batch}, already returned: {already_returned})."
                )
                continue

            # Reduce remaining_quantity from PURCHASE batch (LIFO for returns)
            # and create a Ledger entry per batch at the original effective cost
            batches = Ledger.objects.select_for_update().filter(
                purchase=original_purchase,
                product=product,
                entry_type=Ledger.EntryType.PURCHASE,  # ← explicit
                remaining_quantity__gt=0,
            ).order_by("-id")

            qty_to_remove = quantity
            for batch in batches:
                if qty_to_remove <= 0:
                    break
                remove = min(batch.remaining_quantity, qty_to_remove)
                batch.remaining_quantity -= remove
                batch.save(update_fields=["remaining_quantity"])

                # Use batch.unit_price (effective discounted cost) so the
                # PURCHASE_RETURN entry mirrors exactly what was recorded on
                # the original PURCHASE ledger entry.
                Ledger.objects.create(
                    inventory=inventory,
                    product=product,
                    purchase=original_purchase,
                    supplier=purchase_return.supplier,
                    entry_type=Ledger.EntryType.PURCHASE_RETURN,
                    quantity=-remove,
                    unit_price=batch.unit_price,
                    total_price=batch.unit_price * remove,
                    remaining_quantity=0,
                )
                qty_to_remove -= remove

            PurchaseReturnItem.objects.create(purchase_return=purchase_return, **item_data)
            subtotal += price * quantity  # debit note value at original purchase price
            Ledger.recalculate_product_quantity(product)

        if errors:
            raise serializers.ValidationError({"items": errors})

        purchase_return.subtotal = subtotal
        purchase_return.total = subtotal
        purchase_return.save(update_fields=["subtotal", "total"])
        return purchase_return


class PurchaseReturnDetailSerializer(PurchaseReturnSerializer):
    """Read-only detailed view with all nested info."""

    class Meta(PurchaseReturnSerializer.Meta):
        pass


# ============================================================
# SALE RETURN SERIALIZERS
# ============================================================

class SaleReturnItemSerializer(serializers.ModelSerializer):
    product_name  = serializers.CharField(source="product.product_name", read_only=True)
    sku = serializers.CharField(source="product.sku", read_only=True)
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    supplier      = serializers.PrimaryKeyRelatedField(
        queryset=Supplier.objects.all(), required=False, allow_null=True
    )
    max_returnable = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = SaleReturnItem
        fields = [
            "id", "product", "product_name", "sku",
            "supplier", "supplier_name",
            "quantity", "price", "max_returnable",
        ]
        read_only_fields = ["id", "product_name", "sku", "supplier_name", "max_returnable"]

    def get_max_returnable(self, obj):
        sale_item_qs = obj.sale_return.original_sale.items.filter(product=obj.product)
        if obj.supplier_id:
            sale_item_qs = sale_item_qs.filter(supplier_id=obj.supplier_id)
        sale_item = sale_item_qs.first()
        if not sale_item:
            return 0
        already = _already_returned_from_sale(
            obj.product,
            obj.sale_return.original_sale,
            exclude_return=obj.sale_return,
            supplier=obj.supplier,
        )
        return max(sale_item.quantity - already, 0)


class SaleReturnSerializer(serializers.ModelSerializer):
    items = SaleReturnItemSerializer(many=True)
    customer_name  = serializers.CharField(source="customer.name", read_only=True)
    inventory_name = serializers.CharField(source="inventory.inventory_name", read_only=True)
    sale_info      = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = SaleReturn
        fields = [
            "id",
            "original_sale", "sale_info",
            "customer", "customer_name",
            "inventory", "inventory_name",
            "return_date", "reason", "notes",
            "status", "credit_note_number",
            "subtotal", "total",
            "items",
            "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "subtotal", "total",
            "customer_name", "inventory_name", "sale_info",
            "created_at", "updated_at",
        ]

    def get_sale_info(self, obj):
        s = obj.original_sale
        return {
            "id": s.id,
            "sale_date": s.sale_date,
            "total": str(s.total),
        }

    def validate(self, attrs):
        items = attrs.get("items", [])
        if not items:
            raise serializers.ValidationError({"items": "At least one item is required."})

        original_sale = attrs.get("original_sale")
        inventory     = attrs.get("inventory")

        if original_sale and inventory:
            if original_sale.inventory_id != inventory.id:
                raise serializers.ValidationError({
                    "inventory": "Inventory must match the original sale inventory."
                })

        return attrs

    @transaction.atomic
    def create(self, validated_data):
        items_data = validated_data.pop("items")
        sale_return = SaleReturn.objects.create(**validated_data)
        original_sale = sale_return.original_sale
        inventory = sale_return.inventory

        errors = []
        subtotal = Decimal("0")

        for item_data in items_data:
            product  = item_data["product"]
            quantity = item_data["quantity"]
            price    = Decimal(str(item_data["price"]))
            supplier = item_data.get("supplier")  # Supplier instance or None

            # Find the matching sale item for this product+supplier combination
            sale_item_qs = original_sale.items.filter(product=product)
            if supplier:
                sale_item_qs = sale_item_qs.filter(supplier=supplier)
            sale_item = sale_item_qs.first()
            if not sale_item:
                supplier_label = f" (supplier: {supplier.name})" if supplier else ""
                errors.append(
                    f"'{product.product_name}'{supplier_label} was not in Sale #{original_sale.id}."
                )
                continue

            # Already returned for this specific product+supplier combo
            already_returned = _already_returned_from_sale(
                product, original_sale,
                exclude_return=sale_return,
                supplier=supplier,
            )

            max_returnable = sale_item.quantity - already_returned
            if quantity > max_returnable:
                supplier_label = f" (supplier: {supplier.name})" if supplier else ""
                errors.append(
                    f"'{product.product_name}'{supplier_label}: Cannot return {quantity}. "
                    f"Max returnable: {max_returnable}."
                )
                continue

            # ── FIFO restoration — filter by supplier so each return item
            #    restores to the exact purchase batch it came from ──────────
            consumption_filter = dict(
                sale=original_sale,
                product=product,
                entry_type=Ledger.EntryType.SALE,
            )
            if supplier:
                consumption_filter["supplier"] = supplier

            consumption_entries = Ledger.objects.select_for_update().filter(
                **consumption_filter
            ).order_by("id")

            qty_to_restore = quantity

            for entry in consumption_entries:
                if qty_to_restore <= 0:
                    break

                # How much has already been returned TO this specific batch
                # across previous return transactions for this sale
                already_restored = Ledger.objects.filter(
                    sale=original_sale,
                    product=product,
                    entry_type=Ledger.EntryType.SALE_RETURN,
                    source_purchase_ledger=entry.source_purchase_ledger,
                ).aggregate(total=Sum("quantity"))["total"] or 0

                max_restorable_from_entry = abs(entry.quantity) - already_restored
                if max_restorable_from_entry <= 0:
                    continue

                restore = min(max_restorable_from_entry, qty_to_restore)

                # Determine cost price and restore the source batch
                if entry.source_purchase_ledger:
                    cost_price = entry.source_purchase_ledger.unit_price
                    source_batch = entry.source_purchase_ledger
                    source_batch.remaining_quantity += restore
                    source_batch.save(update_fields=["remaining_quantity"])
                else:
                    # Fallback for legacy entries without source link
                    cost_price = entry.unit_price
                    source_batch = None
                    fallback = Ledger.objects.filter(
                        product=product,
                        inventory=inventory,
                        entry_type=Ledger.EntryType.PURCHASE,
                    ).order_by("-id").first()
                    if fallback:
                        fallback.remaining_quantity += restore
                        fallback.save(update_fields=["remaining_quantity"])

                Ledger.objects.create(
                    inventory=inventory,
                    product=product,
                    sale=original_sale,
                    supplier=source_batch.supplier if source_batch else supplier,
                    entry_type=Ledger.EntryType.SALE_RETURN,
                    quantity=restore,
                    unit_price=cost_price,
                    total_price=cost_price * restore,
                    remaining_quantity=0,
                    source_purchase_ledger=source_batch,
                )

                qty_to_restore -= restore

            SaleReturnItem.objects.create(sale_return=sale_return, **item_data)
            subtotal += price * quantity  # credit note value at selling price
            Ledger.recalculate_product_quantity(product)

        if errors:
            raise serializers.ValidationError({"items": errors})

        sale_return.subtotal = subtotal
        sale_return.total = subtotal
        sale_return.save(update_fields=["subtotal", "total"])
        return sale_return


class SaleReturnDetailSerializer(SaleReturnSerializer):
    """Read-only detailed view with all nested info."""

    class Meta(SaleReturnSerializer.Meta):
        pass


# ============================================================
# PREVIEW SERIALIZERS (check before creating)
# ============================================================

class PurchaseReturnPreviewSerializer(serializers.Serializer):
    """
    Returns what can be returned for each product in a purchase.
    Use GET /purchase-returns/preview/?purchase_id=X
    """
    purchase_id = serializers.IntegerField()

    def validate_purchase_id(self, value):
        from purchase.models import Purchase
        if not Purchase.objects.filter(id=value).exists():
            raise serializers.ValidationError(f"Purchase #{value} does not exist.")
        return value

    def get_preview(self):
        from purchase.models import Purchase
        purchase = Purchase.objects.prefetch_related("items__product").get(
            id=self.validated_data["purchase_id"]
        )
        result = []
        for item in purchase.items.all():
            available   = _get_available_stock_for_purchase(item.product, purchase)
            already_ret = _already_returned_from_purchase(item.product, purchase)
            result.append({
                "product_id":       item.product.id,
                "product_name":     item.product.product_name,
                "sku":              item.product.sku,
                "original_quantity": item.quantity,
                "sold_quantity":    item.quantity - available,
                "already_returned": already_ret,
                "max_returnable":   max(available - already_ret, 0),
                "unit_price":       str(item.price),
            })
        return {
            "purchase_id":   purchase.id,
            "purchase_date": purchase.purchase_date,
            "supplier":      purchase.supplier.name,
            "items":         result,
        }


class SaleReturnPreviewSerializer(serializers.Serializer):
    """
    Returns what can be returned for each product in a sale.
    Use GET /sale-returns/preview/?sale_id=X
    """
    sale_id = serializers.IntegerField()

    def validate_sale_id(self, value):
        from sales.models import Sale
        if not Sale.objects.filter(id=value).exists():
            raise serializers.ValidationError(f"Sale #{value} does not exist.")
        return value

    def get_preview(self):
        from sales.models import Sale
        sale = Sale.objects.prefetch_related("items__product").get(
            id=self.validated_data["sale_id"]
        )
        result = []
        for item in sale.items.all():
            already_ret = _already_returned_from_sale(item.product, sale, supplier=item.supplier)
            result.append({
                "product_id":       item.product.id,
                "product_name":     item.product.product_name,
                "sku":              item.product.sku,
                "sold_quantity":    item.quantity,
                "supplier_name":    item.supplier.name,
                "supplier_id":      item.supplier.id,
                "already_returned": already_ret,
                "max_returnable":   max(item.quantity - already_ret, 0),
                "unit_price":       str(item.price),
            })
        return {
            "sale_id":   sale.id,
            "sale_date": sale.sale_date,
            "customer":  sale.customer.name,
            "items":     result,
        }


class StockAvailabilitySerializer(serializers.Serializer):
    """
    Check available stock for a product in an inventory.
    GET /stock-adjustments/availability/?product_id=X&inventory_id=Y
    """
    product_id   = serializers.IntegerField()
    inventory_id = serializers.IntegerField()

    def get_availability(self):
        product   = Product.objects.get(id=self.validated_data["product_id"])
        from inventory.models import Inventory
        inventory = Inventory.objects.get(id=self.validated_data["inventory_id"])

        available = _get_available_stock(product, inventory)
        total_purchased = Ledger.objects.filter(
            product=product, inventory=inventory, entry_type=Ledger.EntryType.PURCHASE,
        ).aggregate(total=Sum("quantity"))["total"] or 0
        total_sold = total_purchased - available

        return {
            "product_id":       product.id,
            "product_name":     product.product_name,
            "inventory_id":     inventory.id,
            "inventory_name":   inventory.inventory_name,
            "system_quantity":  product.quantity,
            "available_stock":  available,
            "total_purchased":  total_purchased,
            "total_sold":       total_sold,
        }