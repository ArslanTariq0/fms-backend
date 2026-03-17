import logging
from rest_framework import serializers
from sales.models import Sale, SaleItem, SalePayment
from product.models import Product
from django.db import transaction
from django.db.models import Sum
from decimal import Decimal
from history.models import SaleHistory
from inventory.models import Ledger
from django.utils import timezone
from utils.update_tier import SaleUpdateTierMixin  # ← new import
from adjustments.models import SaleReturnItem

logger = logging.getLogger(__name__)


# ===================================================================
# HELPER MIXINS
# ===================================================================
class FIFOMixin:

    @staticmethod
    def consume_stock(product, inventory, sale, quantity, supplier):
        remaining = quantity
        total_cost = Decimal("0")
        consumed = 0

        batch_filter = dict(
            product=product,
            inventory=inventory,
            entry_type__in=[
                Ledger.EntryType.PURCHASE,
                Ledger.EntryType.ADJ_INCREASE,
                Ledger.EntryType.SALE_RETURN,
            ],
            remaining_quantity__gt=0,
        )
        # Supplier-aware FIFO: only consume from batches of the specified supplier
        if supplier is not None:
            batch_filter["supplier"] = supplier

        batches = (
            Ledger.objects
            .select_for_update()
            .filter(**batch_filter)
            .order_by("id")
        )

        for batch in batches:
            if remaining <= 0:
                break
            take = min(batch.remaining_quantity, remaining)
            batch.remaining_quantity -= take
            batch.save(update_fields=["remaining_quantity"])

            Ledger.objects.create(
                inventory=inventory,
                product=product,
                sale=sale,
                supplier=supplier,
                entry_type=Ledger.EntryType.SALE,
                quantity=-take,
                unit_price=batch.unit_price,
                total_price=take * batch.unit_price,
                remaining_quantity=0,
                source_purchase_ledger=batch,
            )

            total_cost += take * batch.unit_price
            consumed += take
            remaining -= take

        if remaining > 0:
            supplier_label = f" (supplier #{supplier.id})" if supplier else ""
            raise serializers.ValidationError({
                "items": [
                    f"Insufficient stock for {product.product_name}{supplier_label}. "
                    f"Available: {consumed}, Requested: {quantity}"
                ]
            })

        return total_cost, consumed

    @staticmethod
    def restore_stock(sale):
        sale_ledgers = (
            Ledger.objects
            .filter(sale=sale, entry_type=Ledger.EntryType.SALE)
            .select_related("product", "source_purchase_ledger")
        )
        affected_products = set()

        for entry in sale_ledgers:
            qty_to_restore = abs(entry.quantity)
            affected_products.add(entry.product.id)

            if entry.source_purchase_ledger:
                source = entry.source_purchase_ledger
                source.remaining_quantity += qty_to_restore
                source.save(update_fields=["remaining_quantity"])
            else:
                fallback = (
                    Ledger.objects
                    .filter(
                        product=entry.product,
                        inventory=entry.inventory,
                        entry_type=Ledger.EntryType.PURCHASE,
                    )
                    .order_by("-id")
                    .first()
                )
                if fallback:
                    fallback.remaining_quantity += qty_to_restore
                    fallback.save(update_fields=["remaining_quantity"])

        sale_ledgers.delete()
        return affected_products


class HistoryMixin:

    @staticmethod
    def serialize_items_for_history(items):
        return [
            {
                "product_id": item.get('product_id') or item.get('product'),
                "product_name": item.get('product__product_name') or item.get('product_name'),
                "supplier_id": item.get('supplier_id'),  # ← NEW
                "supplier_name": item.get('supplier__name'),
                "quantity": item.get('quantity'),
                "price": float(item.get('price', 0)),
            }
            for item in items
        ]

    @staticmethod
    def log_sale_history(sale, user, old_items, new_items, action, old_instance=None):
        SaleHistory.objects.create(
            sale=sale,
            performed_by=user,
            action=action,
            old_customer=old_instance.customer_id if old_instance else None,
            new_customer=sale.customer_id,
            old_inventory=old_instance.inventory_id if old_instance else None,
            new_inventory=sale.inventory_id,
            old_sale_date=old_instance.sale_date if old_instance else None,
            new_sale_date=sale.sale_date,
            old_payment_status=old_instance.payment_status if old_instance else None,
            new_payment_status=sale.payment_status,
            old_subtotal=float(old_instance.subtotal) if old_instance else None,
            new_subtotal=float(sale.subtotal),
            old_discount=float(old_instance.discount) if old_instance else None,
            new_discount=float(sale.discount),
            old_total=float(old_instance.total) if old_instance else None,
            new_total=float(sale.total),
            old_items=old_items,
            new_items=new_items,
            change_description=f"Sale {action.lower()}",
        )


# ===================================================================
# SALE ITEM SERIALIZER
# ===================================================================
class SaleItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source='product.product_name', read_only=True)
    sku = serializers.CharField(source='product.sku', read_only=True)
    supplier_name = serializers.CharField(source='supplier.name', read_only=True)

    class Meta:
        model = SaleItem
        fields = ['id', 'product', 'product_name', 'supplier', 'supplier_name', 'quantity', 'price','sku']
        read_only_fields = ['id', 'product_name', 'supplier_name']

    def validate_quantity(self, value):
        if value <= 0:
            raise serializers.ValidationError("Quantity must be greater than zero.")
        return value

    def validate_price(self, value):
        if value < 0:
            raise serializers.ValidationError("Price cannot be negative.")
        return value

    def validate(self, attrs):
        if attrs.get('supplier') is None:
            raise serializers.ValidationError({'supplier': 'Supplier is required for each sale item.'})

        if attrs.get('price') <= 0:
            raise serializers.ValidationError({'price': 'Unit Price of each sale item should be greater than 0.'})
        return attrs


# ===================================================================
# SALE ITEM DETAIL SERIALIZER (READ-ONLY — used in SaleDetailSerializer)
# ===================================================================
class SaleItemDetailSerializer(SaleItemSerializer):
    original_quantity = serializers.SerializerMethodField()
    returned_quantity = serializers.SerializerMethodField()
    net_quantity = serializers.SerializerMethodField()
    original_total = serializers.SerializerMethodField()
    returned_amount = serializers.SerializerMethodField()
    net_total = serializers.SerializerMethodField()

    class Meta(SaleItemSerializer.Meta):
        fields = SaleItemSerializer.Meta.fields + [
            'original_quantity', 'returned_quantity', 'net_quantity',
            'original_total', 'returned_amount', 'net_total',
        ]

    def get_original_quantity(self, obj):
        return obj.quantity

    def get_returned_quantity(self, obj):
        return self.context.get('sale_return_map', {}).get(obj.product_id, 0)

    def get_net_quantity(self, obj):
        net = obj.quantity - self.get_returned_quantity(obj)
        if net < 0:
            logger.warning(
                "Data integrity: net_quantity < 0 for SaleItem id=%s (sale=%s, product=%s)",
                obj.id, obj.sale_id, obj.product_id,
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
# SALE SERIALIZER (CREATE / UPDATE)
# ===================================================================
class SaleSerializer(SaleUpdateTierMixin, FIFOMixin, HistoryMixin,
                     serializers.ModelSerializer):
    """
    Main serializer for creating and updating sales.

    Response always includes `update_tier`:
    {
        "tier": "FULL" | "HEADER_ONLY" | "LOCKED",
        "allowed_fields": [...],
        "reasons": [...]
    }
    The frontend uses this to decide which form fields to enable.
    """

    items = SaleItemSerializer(many=True)
    customer_name = serializers.CharField(source='customer.name', read_only=True)
    inventory_name = serializers.CharField(source='inventory.inventory_name', read_only=True)

    amount_paid = serializers.DecimalField(
        max_digits=14, decimal_places=2, required=False, write_only=True
    )
    payment_method = serializers.ChoiceField(
        choices=SalePayment.PaymentMethod.choices, required=False, write_only=True
    )
    paid_amount = serializers.SerializerMethodField(read_only=True)
    method_of_payment = serializers.SerializerMethodField(read_only=True)

    # ── NEW: tier field ────────────────────────────────────────────
    update_tier = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Sale
        fields = [
            'id',
            'customer', 'customer_name',
            'inventory', 'inventory_name',
            'sale_date',
            'payment_status',
            'subtotal', 'discount', 'total',
            'paid_amount', 'method_of_payment',
            'amount_paid', 'payment_method',
            'items',
            'update_tier',  # ← new
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'subtotal', 'total',
            'customer_name', 'inventory_name',
            'created_at', 'updated_at',
        ]

    # ── Validation ─────────────────────────────────────────────────
    def validate(self, attrs):
        discount = attrs.get('discount')
        if discount is not None and discount < 0:
            raise serializers.ValidationError({'discount': 'Discount cannot be negative.'})

        items = attrs.get('items', [])
        inventory = attrs.get('inventory')

        if items and inventory:
            from collections import defaultdict
            from django.db.models import Sum

            # Aggregate quantities per (product, supplier) to catch duplicates
            combo_totals = defaultdict(int)
            for item in items:
                key = (item['product'], item.get('supplier'))
                combo_totals[key] += item['quantity']

            errors = []
            for (product, supplier), total_qty in combo_totals.items():
                batch_filter = dict(
                    product=product,
                    inventory=inventory,
                    entry_type__in=[
                        Ledger.EntryType.PURCHASE,
                        Ledger.EntryType.ADJ_INCREASE,
                        Ledger.EntryType.SALE_RETURN,
                    ],
                    remaining_quantity__gt=0,
                )
                if supplier is not None:
                    batch_filter['supplier'] = supplier

                available = Ledger.objects.filter(**batch_filter).aggregate(
                    total=Sum('remaining_quantity')
                )['total'] or 0

                if total_qty > available:
                    supplier_label = f" (supplier: {supplier.name})" if supplier else ""
                    errors.append(
                        f"'{product.product_name}'{supplier_label}: "
                        f"requested {total_qty} but only {available} available."
                    )

            if errors:
                raise serializers.ValidationError({'items': errors})

        return attrs

    # ── SerializerMethodField helpers ──────────────────────────────
    def get_paid_amount(self, obj):
        payment = obj.payments.order_by('-id').first()
        return payment.amount_paid if payment else None

    def get_method_of_payment(self, obj):
        payment = obj.payments.order_by('-id').first()
        return payment.payment_method if payment else None

    # get_update_tier is provided by SaleUpdateTierMixin

    # ── Payment helper ─────────────────────────────────────────────
    def _create_automatic_payment(self, sale, amount_paid, payment_method):
        if sale.payment_status == Sale.PaymentStatus.PENDING:
            return
        actual_amount = (
            sale.total
            if sale.payment_status == Sale.PaymentStatus.FULL
            else amount_paid or Decimal('0')
        )
        if actual_amount <= 0:
            return
        SalePayment.objects.create(
            sale=sale,
            payment_date=sale.sale_date,
            amount_paid=actual_amount,
            payment_method=payment_method,
        )
        if actual_amount >= sale.total:
            sale.payment_status = Sale.PaymentStatus.FULL
        elif actual_amount > 0:
            sale.payment_status = Sale.PaymentStatus.PARTIAL
        sale.save(update_fields=['payment_status'])

    # ── Items helper ───────────────────────────────────────────────
    def _process_sale_items(self, sale, items_data):
        subtotal = Decimal('0')
        affected_products = set()

        for item_data in items_data:
            product = item_data['product']
            quantity = item_data['quantity']
            unit_price = item_data.get('price')
            supplier = item_data.get('supplier')

            if unit_price is None:
                raise serializers.ValidationError(
                    {'items': ['Each item must include a valid price.']}
                )
            unit_price = Decimal(unit_price)

            cost, consumed = self.consume_stock(
                product=product, inventory=sale.inventory,
                sale=sale, quantity=quantity, supplier=supplier
            )
            SaleItem.objects.create(
                sale=sale, product=product, quantity=consumed, price=unit_price, supplier=supplier
            )
            subtotal += unit_price * Decimal(consumed)
            affected_products.add(product)

        return subtotal, affected_products

    # ── CREATE ─────────────────────────────────────────────────────
    @transaction.atomic
    def create(self, validated_data):
        request = self.context.get('request')
        user = request.user if request and hasattr(request, 'user') else None
        items_data = validated_data.pop('items')
        amount_paid = validated_data.pop('amount_paid', None)
        payment_method = validated_data.pop('payment_method', None)
        payment_status = validated_data.get('payment_status')
        discount = validated_data.get('discount', Decimal('0'))

        if not items_data:
            raise serializers.ValidationError({'items': ['At least one item is required.']})

        estimated_subtotal = sum(
            Decimal(str(i.get('quantity', 0))) * Decimal(str(i.get('price', 0)))
            for i in items_data
        )
        if discount > estimated_subtotal:
            raise serializers.ValidationError({
                'discount': [f'Discount (Rs.{discount}) cannot exceed subtotal (Rs.{estimated_subtotal}).']
            })
        estimated_total = estimated_subtotal - discount
        if estimated_total <= 0:
            raise serializers.ValidationError(
                {'total': ['Cannot create a sale with total amount of zero.']}
            )

        if payment_status == Sale.PaymentStatus.PARTIAL:
            if not amount_paid:
                raise serializers.ValidationError(
                    {'amount_paid': ['Amount paid is required for PARTIAL payment.']}
                )
            if amount_paid <= 0:
                raise serializers.ValidationError({'amount_paid': ['Amount must be greater than 0.']})
            # If amount_paid covers the full total, auto-promote to FULL — no error needed.

        if payment_status == Sale.PaymentStatus.FULL:
            if not payment_method:
                raise serializers.ValidationError(
                    {'payment_method': ['Payment method is required for FULL payment.']}
                )
            if amount_paid and amount_paid != estimated_total:
                raise serializers.ValidationError(
                    {'amount_paid': [f'For FULL payment, amount must equal Rs.{estimated_total}.']}
                )

        sale = Sale.objects.create(**validated_data)

        subtotal, affected_products = self._process_sale_items(sale, items_data)
        sale.subtotal = subtotal
        sale.total = subtotal - sale.discount
        sale.save(update_fields=['subtotal', 'total'])

        self._create_automatic_payment(sale, amount_paid, payment_method)

        for product in affected_products:
            Ledger.recalculate_product_quantity(product)

        self.log_sale_history(
            sale=sale, user=user, old_items=None,
            new_items=self.serialize_items_for_history(
                list(sale.items.values('product_id', 'product__product_name', 'supplier_id', 'supplier__name',
                                       'quantity', 'price'))
            ),
            action="CREATED",
        )
        return sale

    # ── UPDATE ─────────────────────────────────────────────────────
    @transaction.atomic
    def update(self, instance, validated_data):
        request = self.context.get('request')
        user = request.user if request and hasattr(request, 'user') else None

        # 🔴 TIER 3 – LOCKED
        if instance.payment_status == Sale.PaymentStatus.FULL:
            raise serializers.ValidationError({
                "non_field_errors": ["This sale is fully paid and cannot be modified."]
            })

        payment_exists = instance.payments.exists()
        return_exists = Ledger.objects.filter(
            entry_type=Ledger.EntryType.SALE_RETURN, sale=instance
        ).exists()

        business_activity_exists = payment_exists or return_exists

        # 🟡 TIER 2 – HEADER-ONLY
        if business_activity_exists:
            reasons = []
            if payment_exists: reasons.append("payments exist")
            if return_exists:  reasons.append("sale return exists")

            allowed_fields = {"customer", "sale_date", "invoice_number"}
            disallowed_fields = set(validated_data.keys()) - allowed_fields
            if disallowed_fields:
                raise serializers.ValidationError({
                    "non_field_errors": [
                        f"This sale cannot be fully updated because {', '.join(reasons)}. "
                        f"Only customer, sale_date and invoice_number can be modified."
                    ]
                })

            for attr in allowed_fields:
                if attr in validated_data:
                    setattr(instance, attr, validated_data[attr])
            instance.save()
            return instance

        # ✅ TIER 1 – FULL UPDATE
        old_instance = Sale.objects.get(pk=instance.pk)
        old_items = list(
            instance.items.values('product_id', 'product__product_name',
                                  'supplier_id', 'supplier__name',
                                  'quantity', 'price')
        )
        items_data = validated_data.pop('items', None)
        old_products = self.restore_stock(instance)
        instance.items.all().delete()

        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        new_products = set()
        if items_data:
            subtotal, new_products = self._process_sale_items(instance, items_data)
            instance.subtotal = subtotal
            instance.total = subtotal - instance.discount

        instance.save()

        for product_id in old_products | {p.id for p in new_products}:
            try:
                Ledger.recalculate_product_quantity(Product.objects.get(id=product_id))
            except Product.DoesNotExist:
                pass

        self.log_sale_history(
            sale=instance, user=user,
            old_items=self.serialize_items_for_history(old_items),
            new_items=self.serialize_items_for_history(
                list(instance.items.values('product_id', 'product__product_name', 'supplier_id', 'supplier__name',
                                           'quantity', 'price'))
            ),
            action="UPDATED",
            old_instance=old_instance,
        )
        return instance


# ===================================================================
# SALE PAYMENT SERIALIZER
# ===================================================================
class SalePaymentSerializer(serializers.ModelSerializer):
    sale_total = serializers.DecimalField(
        source='sale.total', max_digits=14, decimal_places=2, read_only=True
    )
    remaining_balance = serializers.SerializerMethodField()

    class Meta:
        model = SalePayment
        fields = [
            'id', 'sale', 'sale_total',
            'payment_date', 'amount_paid', 'payment_method',
            'remaining_balance', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'sale_total', 'remaining_balance', 'created_at', 'updated_at']

    def get_remaining_balance(self, obj):
        total_paid = sum(p.amount_paid for p in obj.sale.payments.all())
        return max(obj.sale.total - total_paid, Decimal('0'))

    def validate(self, attrs):
        sale = attrs.get('sale') or (self.instance.sale if self.instance else None)
        amount_paid = attrs.get('amount_paid') or (self.instance.amount_paid if self.instance else None)
        payment_date = attrs.get('payment_date') or (self.instance.payment_date if self.instance else None)

        if not sale:
            raise serializers.ValidationError({'sale': 'Sale is required.'})
        if payment_date and payment_date > timezone.localdate():
            raise serializers.ValidationError(
                {'payment_date': 'Payment date cannot be in the future.'}
            )

        existing_payments = (
            sale.payments.exclude(pk=self.instance.pk)
            if self.instance else sale.payments.all()
        )
        already_paid = sum(p.amount_paid for p in existing_payments)
        remaining = sale.total - already_paid

        if amount_paid and amount_paid > remaining:
            raise serializers.ValidationError({
                'amount_paid': [f'Payment (Rs.{amount_paid}) exceeds remaining balance (Rs.{remaining}).']
            })
        return attrs

    def _update_sale_status(self, sale):
        total_paid = sum(p.amount_paid for p in sale.payments.all())
        if total_paid >= sale.total:
            sale.payment_status = Sale.PaymentStatus.FULL
        elif total_paid > 0:
            sale.payment_status = Sale.PaymentStatus.PARTIAL
        else:
            sale.payment_status = Sale.PaymentStatus.PENDING
        sale.save(update_fields=['payment_status'])

    @transaction.atomic
    def create(self, validated_data):
        payment = super().create(validated_data)
        self._update_sale_status(payment.sale)
        return payment

    @transaction.atomic
    def update(self, instance, validated_data):
        payment = super().update(instance, validated_data)
        self._update_sale_status(payment.sale)
        return payment


# ===================================================================
# SALE DETAIL SERIALIZER (READ-ONLY)
# ===================================================================
class SaleDetailSerializer(serializers.ModelSerializer):
    customer_name = serializers.CharField(source='customer.name', read_only=True)
    inventory_name = serializers.CharField(source='inventory.inventory_name', read_only=True)
    items = SaleItemDetailSerializer(many=True, read_only=True)
    payments = SalePaymentSerializer(many=True, read_only=True)
    total_paid = serializers.SerializerMethodField()
    remaining_amount = serializers.SerializerMethodField()
    original_total = serializers.SerializerMethodField()
    total_returned_amount = serializers.SerializerMethodField()
    net_total = serializers.SerializerMethodField()
    update_tier = serializers.SerializerMethodField()

    class Meta:
        model = Sale
        fields = [
            'id',
            'customer', 'customer_name',
            'inventory', 'inventory_name',
            'sale_date',
            'payment_status',
            'subtotal', 'discount', 'total',
            'original_total', 'total_returned_amount', 'net_total',
            'total_paid', 'remaining_amount',
            'items', 'payments',
            'update_tier',
            'created_at', 'updated_at',
        ]

    def to_representation(self, instance):
        return_qs = SaleReturnItem.objects.filter(
            sale_return__original_sale=instance
        ).values('product_id').annotate(total=Sum('quantity'))
        self.context['sale_return_map'] = {r['product_id']: r['total'] for r in return_qs}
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
        return_map = self.context.get('sale_return_map', {})
        total = Decimal('0')
        for item in obj.items.all():
            returned = return_map.get(item.product_id, 0)
            total += returned * (item.price or Decimal('0'))
        return total.quantize(Decimal('0.01'))

    def get_net_total(self, obj):
        return (obj.total - self.get_total_returned_amount(obj)).quantize(Decimal('0.01'))

    def get_update_tier(self, obj):
        return SaleUpdateTierMixin().get_update_tier(obj)
