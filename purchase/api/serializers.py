import logging
from rest_framework import serializers
from purchase.models import Purchase, PurchaseItem, PurchasePayment, PurchaseAttachment
from product.models import Product
from inventory.models import Ledger
from history.models import PurchaseHistory
from django.db import transaction
from django.db.models import F, Sum
from decimal import Decimal
from django.utils import timezone
from utils.update_tier import PurchaseUpdateTierMixin  # ← new import
from adjustments.models import PurchaseReturnItem

logger = logging.getLogger(__name__)


# ===================================================================
# HELPER MIXINS
# ===================================================================
class InventoryMixin:

    @staticmethod
    def create_ledger_entries(purchase, items_data, discount=Decimal("0")):
        subtotal = Decimal("0")
        affected_products = set()

        for item_data in items_data:
            product = item_data["product"]
            quantity = item_data["quantity"]
            price = Decimal(str(item_data["price"]))
            expiry_date = item_data.get("expiry_date")

            PurchaseItem.objects.create(
                purchase=purchase,
                product=product,
                quantity=quantity,
                price=price,
                expiry_date=expiry_date,
            )

            subtotal += price * quantity
            affected_products.add(product)

        # Allocate discount proportionally across items for accurate COGS
        discount_ratio = (discount / subtotal) if subtotal > 0 else Decimal("0")

        for item_data in items_data:
            product = item_data["product"]
            quantity = item_data["quantity"]
            price = Decimal(str(item_data["price"]))
            effective_unit_price = price * (1 - discount_ratio)
            effective_total_price = effective_unit_price * quantity

            Ledger.objects.create(
                inventory=purchase.inventory,
                product=product,
                purchase=purchase,
                supplier=purchase.supplier,
                entry_type=Ledger.EntryType.PURCHASE,
                quantity=quantity,
                unit_price=effective_unit_price,
                total_price=effective_total_price,
                remaining_quantity=quantity,
            )

        return subtotal, affected_products

    @staticmethod
    def delete_ledger_entries(purchase):
        entries = Ledger.objects.filter(
            purchase=purchase,
            entry_type=Ledger.EntryType.PURCHASE,
        ).select_related("product")
        affected = {e.product.id for e in entries}
        entries.delete()
        return affected


class HistoryMixin:

    @staticmethod
    def serialize_items_for_history(items):
        return [
            {
                "product_id": i.get('product_id') or i.get('product'),
                "product_name": i.get('product__product_name') or i.get('product_name'),
                "quantity": i.get('quantity'),
                "price": float(i.get('price', 0)),
            }
            for i in items
        ]

    @staticmethod
    def log_purchase_history(purchase, user, old_items, new_items, action, old_instance=None):
        PurchaseHistory.objects.create(
            purchase=purchase,
            performed_by=user,
            action=action,
            old_supplier=old_instance.supplier_id if old_instance else None,
            new_supplier=purchase.supplier_id,
            old_inventory=old_instance.inventory_id if old_instance else None,
            new_inventory=purchase.inventory_id,
            old_purchase_date=old_instance.purchase_date if old_instance else None,
            new_purchase_date=purchase.purchase_date,
            old_payment_status=old_instance.payment_status if old_instance else None,
            new_payment_status=purchase.payment_status,
            old_subtotal=float(old_instance.subtotal) if old_instance else None,
            new_subtotal=float(purchase.subtotal),
            old_discount=float(old_instance.discount) if old_instance else None,
            new_discount=float(purchase.discount),
            old_total=float(old_instance.total) if old_instance else None,
            new_total=float(purchase.total),
            old_items=old_items,
            new_items=new_items,
            change_description=f"Purchase {action.lower()}",
        )


# ===================================================================
# PURCHASE ITEM SERIALIZER
# ===================================================================
class PurchaseItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source='product.product_name', read_only=True)
    sku = serializers.CharField(source='product.sku', read_only=True)
    remaining_quantity = serializers.SerializerMethodField()

    class Meta:
        model = PurchaseItem
        fields = ['id', 'product', 'product_name', 'quantity', 'price', 'remaining_quantity', 'expiry_date','sku']
        read_only_fields = ['id', 'product_name', 'remaining_quantity']

    def get_remaining_quantity(self, obj):
        ledger_row = Ledger.objects.filter(
            purchase=obj.purchase,
            product=obj.product,
            quantity__gt=0,
        ).first()
        return ledger_row.remaining_quantity if ledger_row else 0

    def validate_quantity(self, value):
        if value <= 0:
            raise serializers.ValidationError("Quantity must be greater than zero.")
        return value

    def validate_price(self, value):
        if value < 0:
            raise serializers.ValidationError("Price cannot be negative.")
        return value


# ===================================================================
# PURCHASE ITEM DETAIL SERIALIZER (READ-ONLY — used in PurchaseDetailSerializer)
# ===================================================================
class PurchaseItemDetailSerializer(PurchaseItemSerializer):
    original_quantity = serializers.SerializerMethodField()
    returned_quantity = serializers.SerializerMethodField()
    net_quantity = serializers.SerializerMethodField()
    original_total = serializers.SerializerMethodField()
    returned_amount = serializers.SerializerMethodField()
    net_total = serializers.SerializerMethodField()

    class Meta(PurchaseItemSerializer.Meta):
        fields = PurchaseItemSerializer.Meta.fields + [
            'original_quantity', 'returned_quantity', 'net_quantity',
            'original_total', 'returned_amount', 'net_total',
        ]

    def get_original_quantity(self, obj):
        return obj.quantity

    def get_returned_quantity(self, obj):
        return self.context.get('purchase_return_map', {}).get(obj.product_id, 0)

    def get_net_quantity(self, obj):
        net = obj.quantity - self.get_returned_quantity(obj)
        if net < 0:
            logger.warning(
                "Data integrity: net_quantity < 0 for PurchaseItem id=%s (purchase=%s, product=%s)",
                obj.id, obj.purchase_id, obj.product_id,
            )
        return max(net, 0)

    def get_original_total(self, obj):
        price = obj.price or Decimal('0')
        return (obj.quantity * price).quantize(Decimal('0.01'))

    def get_returned_amount(self, obj):
        price = obj.price or Decimal('0')
        return (self.get_returned_quantity(obj) * price).quantize(Decimal('0.01'))

    def get_net_total(self, obj):
        return (self.get_original_total(obj) - self.get_returned_amount(obj)).quantize(Decimal('0.01'))


# ===================================================================
# PURCHASE ATTACHMENT SERIALIZER
# ===================================================================
class PurchaseAttachmentSerializer(serializers.ModelSerializer):
    purchase = serializers.PrimaryKeyRelatedField(
        queryset=Purchase.objects.all(),
        required=False,
    )

    class Meta:
        model = PurchaseAttachment
        fields = ['id', 'purchase', 'file', 'created_at', 'updated_at']
        read_only_fields = ['id', 'created_at', 'updated_at']

    def update(self, instance, validated_data):
        file = validated_data.get('file', None)
        if file is None:
            instance.file.delete(save=False)
        return super().update(instance, validated_data)

    def validate(self, attrs):
        if not self.parent and not attrs.get('purchase'):
            raise serializers.ValidationError({'purchase': 'This field is required.'})
        if self.instance is None:
            if 'file' not in attrs or not attrs.get('file'):
                raise serializers.ValidationError(
                    {'file': 'This field is required when creating an attachment.'}
                )
        return attrs


# ===================================================================
# PURCHASE SERIALIZER (CREATE / UPDATE)
# ===================================================================
class PurchaseSerializer(PurchaseUpdateTierMixin, InventoryMixin, HistoryMixin,
                         serializers.ModelSerializer):
    """
    Main serializer for creating and updating purchases.

    Response always includes `update_tier`:
    {
        "tier": "FULL" | "HEADER_ONLY" | "LOCKED",
        "allowed_fields": [...],
        "reasons": [...]
    }
    The frontend uses this to decide which form fields to enable.
    """

    items = serializers.JSONField(write_only=True)
    supplier_name = serializers.CharField(source='supplier.name', read_only=True)
    inventory_name = serializers.CharField(source='inventory.inventory_name', read_only=True)

    amount_paid = serializers.DecimalField(
        max_digits=14, decimal_places=2, required=False, write_only=True
    )
    payment_method = serializers.ChoiceField(
        choices=PurchasePayment.PaymentMethod.choices, required=False, write_only=True
    )
    paid_amount = serializers.SerializerMethodField(read_only=True)
    method_of_payment = serializers.SerializerMethodField(read_only=True)
    invoice_number = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    attachments = PurchaseAttachmentSerializer(many=True, required=False, read_only=True)
    is_consumed = serializers.SerializerMethodField(read_only=True)

    # ── NEW: tier field ────────────────────────────────────────────
    update_tier = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Purchase
        fields = [
            'id',
            'supplier', 'supplier_name',
            'inventory', 'inventory_name',
            'purchase_date',
            'payment_status', 'attachments',
            'subtotal', 'discount', 'total',
            'amount_paid', 'payment_method',
            'paid_amount', 'method_of_payment',
            'invoice_number',
            'items',
            'is_consumed',
            'update_tier',  # ← new
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'subtotal', 'total',
            'supplier_name', 'inventory_name',
            'created_at', 'updated_at',
        ]

    # ── Representation ─────────────────────────────────────────────
    def to_representation(self, instance):
        representation = super().to_representation(instance)
        representation['items'] = PurchaseItemSerializer(
            instance.items.all(), many=True
        ).data
        return representation

    # ── Field-level validation ─────────────────────────────────────
    def validate_items(self, value):
        if isinstance(value, str):
            import json
            try:
                value = json.loads(value)
            except json.JSONDecodeError:
                raise serializers.ValidationError("Invalid JSON format for items")

        if not isinstance(value, list):
            raise serializers.ValidationError("Items must be a list")
        if len(value) == 0:
            raise serializers.ValidationError("At least one item is required")

        for idx, item in enumerate(value):
            if not isinstance(item, dict):
                raise serializers.ValidationError(f"Item {idx} must be an object")
            for field in ('product', 'quantity', 'price'):
                if field not in item:
                    raise serializers.ValidationError(f"Item {idx}: {field} is required")
            try:
                from datetime import date
                product_id = int(item['product'])
                quantity = int(item['quantity'])
                price = Decimal(str(item['price']))
                if quantity <= 0:
                    raise serializers.ValidationError(f"Item {idx}: quantity must be > 0")
                if price < 0:
                    raise serializers.ValidationError(f"Item {idx}: price cannot be negative")
                if not Product.objects.filter(id=product_id).exists():
                    raise serializers.ValidationError(
                        f"Item {idx}: product {product_id} does not exist"
                    )
                item['product'] = product_id
                item['quantity'] = quantity
                item['price'] = price

                # Optional expiry_date
                raw_expiry = item.get('expiry_date')
                if raw_expiry:
                    if isinstance(raw_expiry, str):
                        from datetime import datetime
                        try:
                            item['expiry_date'] = datetime.strptime(raw_expiry, '%Y-%m-%d').date()
                        except ValueError:
                            raise serializers.ValidationError(
                                f"Item {idx}: expiry_date must be in YYYY-MM-DD format"
                            )
                    elif isinstance(raw_expiry, date):
                        item['expiry_date'] = raw_expiry
                    if item['expiry_date'] <= date.today():
                        raise serializers.ValidationError(
                            f"Item {idx}: expiry_date must be in the future"
                        )
                else:
                    item['expiry_date'] = None

            except (ValueError, TypeError) as e:
                raise serializers.ValidationError(f"Item {idx}: invalid data – {e}")

        return value

    def validate(self, attrs):
        discount = attrs.get('discount')
        if discount is not None and discount < 0:
            raise serializers.ValidationError({'discount': 'Discount cannot be negative.'})
        return attrs

    # ── SerializerMethodField helpers ──────────────────────────────
    def get_paid_amount(self, obj):
        payment = obj.payments.order_by('-id').first()
        return payment.amount_paid if payment else None

    def get_method_of_payment(self, obj):
        payment = obj.payments.order_by('-id').first()
        return payment.payment_method if payment else None

    def get_is_consumed(self, obj):
        return Ledger.objects.filter(
            purchase=obj, remaining_quantity__lt=F('quantity')
        ).exists()

    # get_update_tier is provided by PurchaseUpdateTierMixin

    # ── Payment helper ─────────────────────────────────────────────
    def _create_automatic_payment(self, purchase, amount_paid, payment_method):
        if purchase.payment_status == Purchase.PaymentStatus.PENDING:
            return
        actual_amount = (
            purchase.total
            if purchase.payment_status == Purchase.PaymentStatus.FULL
            else amount_paid or Decimal('0')
        )
        if actual_amount <= 0:
            return
        PurchasePayment.objects.create(
            purchase=purchase,
            payment_date=purchase.purchase_date,
            amount_paid=actual_amount,
            payment_method=payment_method,
        )
        if actual_amount >= purchase.total:
            purchase.payment_status = Purchase.PaymentStatus.FULL
        elif actual_amount > 0:
            purchase.payment_status = Purchase.PaymentStatus.PARTIAL
        purchase.save(update_fields=['payment_status'])

    # ── CREATE ─────────────────────────────────────────────────────
    @transaction.atomic
    def create(self, validated_data):
        request = self.context.get('request')
        user = request.user if request and hasattr(request, 'user') else None
        items_data = validated_data.pop('items')
        amount_paid = validated_data.pop('amount_paid', None)
        payment_method = validated_data.pop('payment_method', None)
        discount = validated_data.get('discount', Decimal('0'))

        estimated_subtotal = sum(
            Decimal(str(i['quantity'])) * Decimal(str(i['price'])) for i in items_data
        )
        if discount > estimated_subtotal:
            raise serializers.ValidationError({
                'discount': [f'Discount (Rs.{discount}) cannot exceed subtotal (Rs.{estimated_subtotal}).']
            })
        estimated_total = estimated_subtotal - discount
        if estimated_total <= 0:
            raise serializers.ValidationError(
                {'total': ['Cannot create a purchase with total amount of zero.']}
            )

        payment_status = validated_data.get('payment_status')
        if payment_status == Purchase.PaymentStatus.PARTIAL:
            if not amount_paid:
                raise serializers.ValidationError(
                    {'amount_paid': 'Amount paid is required for PARTIAL payment.'}
                )
            if amount_paid <= 0:
                raise serializers.ValidationError(
                    {'amount_paid': 'Amount paid must be > 0.'}
                )
            # If amount_paid covers the full total, auto-promote to FULL — no error needed.
        if amount_paid and amount_paid > estimated_total:
            raise serializers.ValidationError(
                {'amount_paid': f'Cannot exceed total (Rs.{estimated_total}).'}
            )
        if payment_status == Purchase.PaymentStatus.FULL and amount_paid:
            if amount_paid != estimated_total:
                raise serializers.ValidationError(
                    {'amount_paid': f'For FULL payment, must equal Rs.{estimated_total}.'}
                )

        purchase = Purchase.objects.create(**validated_data)

        processed_items = [
            {'product': Product.objects.get(id=i['product']),
             'quantity': i['quantity'], 'price': i['price'], 'expiry_date':i['expiry_date']}
            for i in items_data
        ]
        subtotal, affected_products = self.create_ledger_entries(purchase, processed_items, purchase.discount)
        purchase.subtotal = subtotal
        purchase.total = subtotal - purchase.discount
        purchase.save(update_fields=['subtotal', 'total'])

        if request and hasattr(request, 'FILES'):
            for key in request.FILES.keys():
                if 'attachment' in key.lower():
                    PurchaseAttachment.objects.create(purchase=purchase, file=request.FILES[key])

        if purchase.payment_status != Purchase.PaymentStatus.PENDING:
            self._create_automatic_payment(purchase, amount_paid, payment_method)

        for product in affected_products:
            Ledger.recalculate_product_quantity(product)

        self.log_purchase_history(
            purchase=purchase, user=user, old_items=None,
            new_items=self.serialize_items_for_history(
                list(purchase.items.values('product_id', 'product__product_name', 'quantity', 'price'))
            ),
            action="CREATED",
        )
        return purchase

    # ── UPDATE ─────────────────────────────────────────────────────
    @transaction.atomic
    def update(self, instance, validated_data):
        request = self.context.get('request')
        user = request.user if request and hasattr(request, 'user') else None

        # 🔴 TIER 3 – LOCKED
        if instance.payment_status == Purchase.PaymentStatus.FULL:
            raise serializers.ValidationError({
                "non_field_errors": ["This purchase is fully paid and cannot be modified."]
            })

        payment_exists = instance.payments.exists()
        sale_exists = Ledger.objects.filter(
            entry_type=Ledger.EntryType.SALE,
            source_purchase_ledger__purchase=instance,
        ).exists()
        return_exists = Ledger.objects.filter(
            purchase=instance, entry_type=Ledger.EntryType.PURCHASE_RETURN
        ).exists()

        business_activity_exists = payment_exists or sale_exists or return_exists

        # 🟡 TIER 2 – HEADER-ONLY
        if business_activity_exists:
            reasons = []
            if payment_exists:  reasons.append("payments exist")
            if sale_exists:     reasons.append("stock has been sold")
            if return_exists:   reasons.append("purchase return exists")

            # supplier is locked once stock has been sold
            allowed_fields = {"purchase_date", "invoice_number"}
            if not sale_exists:
                allowed_fields.add("supplier")

            disallowed_fields = set(validated_data.keys()) - allowed_fields
            if disallowed_fields:
                allowed_label = ", ".join(sorted(allowed_fields))
                raise serializers.ValidationError({
                    "non_field_errors": [
                        f"This purchase cannot be fully updated because {', '.join(reasons)}. "
                        f"Only {allowed_label} can be modified."
                    ]
                })

            for attr in allowed_fields:
                if attr in validated_data:
                    setattr(instance, attr, validated_data[attr])
            instance.save()

            # Sync supplier on ledger entries (PURCHASE + PURCHASE_RETURN rows)
            # Safe: sale_exists is False here, so no SALE ledger rows exist for this purchase.
            if 'supplier' in validated_data:
                Ledger.objects.filter(purchase=instance).update(supplier=instance.supplier)

            return instance

        # ✅ TIER 1 – FULL UPDATE
        old_instance = Purchase.objects.get(pk=instance.pk)
        old_items = list(
            instance.items.values('product_id', 'product__product_name', 'quantity', 'price')
        )
        items_data = validated_data.pop("items", None)
        old_products = self.delete_ledger_entries(instance)
        instance.items.all().delete()

        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        new_products = set()
        if items_data:
            processed_items = [
                {'product': Product.objects.get(id=i['product']),
                 'quantity': i['quantity'], 'price': i['price']}
                for i in items_data
            ]
            subtotal, new_products = self.create_ledger_entries(instance, processed_items, instance.discount)
            instance.subtotal = subtotal
            instance.total = subtotal - instance.discount

        instance.save()

        if request and hasattr(request, 'FILES'):
            for key in request.FILES.keys():
                if 'attachment' in key.lower():
                    PurchaseAttachment.objects.create(purchase=instance, file=request.FILES[key])

        for product_id in old_products | {p.id for p in new_products}:
            try:
                Ledger.recalculate_product_quantity(Product.objects.get(id=product_id))
            except Product.DoesNotExist:
                pass

        self.log_purchase_history(
            purchase=instance, user=user,
            old_items=self.serialize_items_for_history(old_items),
            new_items=self.serialize_items_for_history(
                list(instance.items.values('product_id', 'product__product_name', 'quantity', 'price'))
            ),
            action="UPDATED",
            old_instance=old_instance,
        )
        return instance


# ===================================================================
# PURCHASE PAYMENT SERIALIZER
# ===================================================================
class PurchasePaymentSerializer(serializers.ModelSerializer):
    purchase_total = serializers.DecimalField(
        source='purchase.total', max_digits=14, decimal_places=2, read_only=True
    )
    remaining_balance = serializers.SerializerMethodField()

    class Meta:
        model = PurchasePayment
        fields = [
            'id', 'purchase', 'purchase_total',
            'payment_date', 'amount_paid', 'payment_method',
            'remaining_balance', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'purchase_total', 'remaining_balance', 'created_at', 'updated_at']

    def get_remaining_balance(self, obj):
        total_paid = sum(p.amount_paid for p in obj.purchase.payments.all())
        return max(obj.purchase.total - total_paid, Decimal('0'))

    def validate(self, attrs):
        purchase = attrs.get('purchase') or (self.instance.purchase if self.instance else None)
        amount_paid = attrs.get('amount_paid') or (self.instance.amount_paid if self.instance else None)
        payment_date = attrs.get('payment_date') or (self.instance.payment_date if self.instance else None)

        if not purchase:
            raise serializers.ValidationError({'purchase': 'Purchase is required.'})
        if payment_date and payment_date > timezone.localdate():
            raise serializers.ValidationError(
                {'payment_date': 'Payment date cannot be in the future.'}
            )

        existing_payments = (
            purchase.payments.exclude(pk=self.instance.pk)
            if self.instance else purchase.payments.all()
        )
        already_paid = sum(p.amount_paid for p in existing_payments)
        remaining = purchase.total - already_paid

        if amount_paid and amount_paid > remaining:
            raise serializers.ValidationError({
                'amount_paid': f'Payment (Rs.{amount_paid}) exceeds remaining balance (Rs.{remaining}).'
            })
        return attrs

    def _update_purchase_status(self, purchase):
        total_paid = sum(p.amount_paid for p in purchase.payments.all())
        if total_paid >= purchase.total:
            purchase.payment_status = Purchase.PaymentStatus.FULL
        elif total_paid > 0:
            purchase.payment_status = Purchase.PaymentStatus.PARTIAL
        else:
            purchase.payment_status = Purchase.PaymentStatus.PENDING
        purchase.save(update_fields=['payment_status'])

    @transaction.atomic
    def create(self, validated_data):
        payment = super().create(validated_data)
        self._update_purchase_status(payment.purchase)
        return payment

    @transaction.atomic
    def update(self, instance, validated_data):
        payment = super().update(instance, validated_data)
        self._update_purchase_status(payment.purchase)
        return payment


# ===================================================================
# PURCHASE DETAIL SERIALIZER (READ-ONLY)
# ===================================================================
class PurchaseDetailSerializer(serializers.ModelSerializer):
    supplier_name = serializers.CharField(source='supplier.name', read_only=True)
    inventory_name = serializers.CharField(source='inventory.inventory_name', read_only=True)
    items = PurchaseItemDetailSerializer(many=True, read_only=True)
    payments = PurchasePaymentSerializer(many=True, read_only=True)
    attachments = PurchaseAttachmentSerializer(many=True, read_only=True)
    total_paid = serializers.SerializerMethodField()
    remaining_amount = serializers.SerializerMethodField()
    original_total = serializers.SerializerMethodField()
    total_returned_amount = serializers.SerializerMethodField()
    net_total = serializers.SerializerMethodField()
    update_tier = serializers.SerializerMethodField()

    class Meta:
        model = Purchase
        fields = [
            'id',
            'supplier', 'supplier_name',
            'inventory', 'inventory_name',
            'purchase_date',
            'payment_status', 'attachments',
            'subtotal', 'discount', 'total',
            'original_total', 'total_returned_amount', 'net_total',
            'total_paid', 'remaining_amount',
            'items', 'payments',
            'update_tier',
            'created_at', 'updated_at',
        ]

    def to_representation(self, instance):
        return_qs = PurchaseReturnItem.objects.filter(
            purchase_return__original_purchase=instance
        ).values('product_id').annotate(total=Sum('quantity'))
        self.context['purchase_return_map'] = {r['product_id']: r['total'] for r in return_qs}
        return super().to_representation(instance)

    def get_total_paid(self, obj):
        return sum(p.amount_paid for p in obj.payments.all())

    def get_remaining_amount(self, obj):
        return max(obj.total - self.get_total_paid(obj), Decimal('0'))

    def get_original_total(self, obj):
        return sum(
            (item.quantity * (item.price or Decimal('0')) for item in obj.items.all()),
            Decimal('0'),
        ).quantize(Decimal('0.01'))

    def get_total_returned_amount(self, obj):
        return_map = self.context.get('purchase_return_map', {})
        total = Decimal('0')
        for item in obj.items.all():
            returned = return_map.get(item.product_id, 0)
            total += returned * (item.price or Decimal('0'))
        return total.quantize(Decimal('0.01'))

    def get_net_total(self, obj):
        return (obj.total - self.get_total_returned_amount(obj)).quantize(Decimal('0.01'))

    def get_update_tier(self, obj):
        return PurchaseUpdateTierMixin().get_update_tier(obj)
