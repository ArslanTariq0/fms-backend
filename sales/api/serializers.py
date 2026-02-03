# sales/api/serializers.py
from rest_framework import serializers
from sales.models import Sale, SaleItem, SalePayment
from product.models import Product
from customer.models import Customer
from django.db import transaction
from decimal import Decimal
from history.models import SaleHistory
from inventory.models import Ledger


class SaleItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source='product.product_name', read_only=True)

    class Meta:
        model = SaleItem
        fields = [
            'id',
            'product',
            'product_name',
            'quantity',
            'price',
        ]


class SaleSerializer(serializers.ModelSerializer):
    items = SaleItemSerializer(many=True)
    customer_name = serializers.CharField(source='customer.name', read_only=True)
    inventory_name = serializers.CharField(source='inventory.inventory_name', read_only=True)
    payment_method=serializers.CharField(source='payment_method.payment_method', write_only=True,required=False)

    amount_paid = serializers.DecimalField(
        max_digits=14, decimal_places=2,
        required=False, write_only=True
    )

    class Meta:
        model = Sale
        fields = [
            'id',
            'customer', 'customer_name',
            'inventory', 'inventory_name',
            'sale_date',
            'payment_status',
            'subtotal', 'discount', 'total',
            'amount_paid',
            'items','payment_method',
            'created_at', 'updated_at'
        ]
        read_only_fields = [
            'subtotal', 'total',
            'customer_name', 'inventory_name',
            'created_at', 'updated_at'
        ]

    # ----------------------------------------------------------
    # VALIDATION
    # ----------------------------------------------------------
    def validate(self, attrs):
        status = attrs.get('payment_status')
        amount_paid = attrs.get('amount_paid')

        if status == Sale.PaymentStatus.PARTIAL:

            if not amount_paid:
                raise serializers.ValidationError(
                    {"amount_paid": "Paid amount is required when Payment Status is Partial."}
                )

            if amount_paid is not None and amount_paid <= 0:
                raise serializers.ValidationError(
                    {"amount_paid": "Paid Amount must be greater than zero."}
                )

        return attrs

    # ----------------------------------------------------------
    # AUTO-CREATE PAYMENT HELPER
    # ----------------------------------------------------------
    def _create_payment_if_needed(self, sale, amount_paid_input,payment_status,payment_method):
        if payment_status == Sale.PaymentStatus.PENDING:
            return

        if payment_status == Sale.PaymentStatus.FULL:
            actual_paid = sale.total
        else:                                       # PARTIAL
            actual_paid = amount_paid_input

        remaining = sale.total - actual_paid

        if remaining <= 0:
            payment_status = Sale.PaymentStatus.FULL
        else:
            payment_status = Sale.PaymentStatus.PARTIAL

        SalePayment.objects.create(
            sale=sale,
            payment_date=sale.sale_date,            # same date as the sale
            amount_paid=actual_paid,
            payment_method=payment_method.get('payment_method'),
        )

        # Correct parent status to match reality
        sale.payment_status = payment_status
        sale.save(update_fields=['payment_status'])

    # ----------------------------------------------------------
    # FIFO CONSUMPTION
    # ----------------------------------------------------------
    def consume_fifo(self, product, inventory, sale, qty):
        remaining = qty
        total_cost = Decimal("0")

        batches = (
            Ledger.objects
            .select_for_update()
            .filter(
                product=product,
                inventory=inventory,
                quantity__gt=0,
                remaining_quantity__gt=0
            )
            .order_by('id')
        )

        for batch in batches:
            if remaining <= 0:
                break

            take = min(batch.remaining_quantity, remaining)
            batch.remaining_quantity -= take
            batch.save(update_fields=['remaining_quantity'])

            Ledger.objects.create(
                inventory=inventory,
                product=product,
                sale=sale,
                quantity=-take,
                unit_price=batch.unit_price,
                total_price=take * batch.unit_price,
                remaining_quantity=0,
                source_purchase_ledger=batch
            )

            total_cost += take * batch.unit_price
            remaining -= take

        if remaining > 0:
            raise serializers.ValidationError(
                f"Insufficient stock for {product.product_name}. Short by {remaining} units."
            )

        return total_cost

    # ----------------------------------------------------------
    # RESTORE FIFO (ON UPDATE)
    # ----------------------------------------------------------
    def restore_fifo(self, sale):
        sale_ledgers = (
            Ledger.objects
            .filter(sale=sale)
            .select_related('source_purchase_ledger', 'product')
        )

        for entry in sale_ledgers:
            qty_to_restore = abs(entry.quantity)

            if entry.source_purchase_ledger:
                source = entry.source_purchase_ledger
                source.remaining_quantity += qty_to_restore
                source.save(update_fields=['remaining_quantity'])
            else:
                batches = (
                    Ledger.objects
                    .filter(
                        product=entry.product,
                        inventory=entry.inventory,
                        quantity__gt=0
                    )
                    .order_by('id')
                )
                for batch in batches:
                    if qty_to_restore <= 0:
                        break
                    batch.remaining_quantity += qty_to_restore
                    batch.save(update_fields=['remaining_quantity'])
                    qty_to_restore = 0

        affected_products = list(
            sale_ledgers.values_list('product', flat=True).distinct()
        )

        sale_ledgers.delete()

        for product in Product.objects.filter(id__in=affected_products):
            Ledger.recalculate_product_quantity(product)

    # ----------------------------------------------------------
    # SERIALIZE ITEMS (dicts only)
    # ----------------------------------------------------------
    def serialize_items(self, items):
        serialized = []
        for i in items:
            serialized.append({
                "product_id": i.get('product_id'),
                "product_name": i.get('product__product_name') or i.get('product_name'),
                "quantity": i.get('quantity'),
                "price": float(i.get('price', 0))
            })
        return serialized

    # ----------------------------------------------------------
    # HISTORY RECORDING
    # ----------------------------------------------------------
    def record_history(self, sale, user, old_items, new_items, action, old_instance):
        SaleHistory.objects.create(
            sale=sale,
            performed_by=user,
            action=action,
            old_customer=old_instance.customer.id if old_instance else None,
            new_customer=sale.customer.id,
            old_inventory=old_instance.inventory.id if old_instance else None,
            new_inventory=sale.inventory.id,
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
            old_items=self.serialize_items(old_items) if old_items else None,
            new_items=self.serialize_items(new_items) if new_items else None,
            change_description=f"Sale {action.lower()}"
        )

    # ----------------------------------------------------------
    # CREATE SALE
    # ----------------------------------------------------------
    def create(self, validated_data):
        request = self.context.get('request')
        user = request.user if request and request.user.is_authenticated else None

        items_data = validated_data.pop('items')
        amount_paid_input = validated_data.pop('amount_paid', None)
        payment_method = validated_data.pop('payment_method', None)

        with transaction.atomic():
            sale = Sale.objects.create(**validated_data)
            subtotal = Decimal("0")
            touched_products = set()

            for item in items_data:
                product = item['product']
                qty = item['quantity']
                price = item.get('price', 0)

                cost = self.consume_fifo(
                    product=product,
                    inventory=sale.inventory,
                    sale=sale,
                    qty=qty
                )

                SaleItem.objects.create(
                    sale=sale,
                    product=product,
                    quantity=qty,
                    price=price,
                )

                subtotal += qty*price
                touched_products.add(product)

            sale.subtotal = subtotal
            sale.total = subtotal - sale.discount
            sale.save(update_fields=['subtotal', 'total'])

            # --- AUTO PAYMENT (runs AFTER total is finalised) ---
            self._create_payment_if_needed(sale, amount_paid_input,validated_data.get('payment_status'),payment_method)

            for product in touched_products:
                Ledger.recalculate_product_quantity(product)

            self.record_history(
                sale=sale,
                user=user,
                old_items=None,
                new_items=list(sale.items.values()),
                action="CREATED",
                old_instance=None
            )

        return sale

    # ----------------------------------------------------------
    # UPDATE SALE (no auto-payment on update)
    # ----------------------------------------------------------
    def update(self, instance, validated_data):
        request = self.context.get('request')
        user = request.user if request and request.user.is_authenticated else None

        items_data = validated_data.pop('items')
        validated_data.pop('amount_paid', None)         # ignored on update

        with transaction.atomic():
            old_instance = Sale.objects.get(pk=instance.pk)
            old_items = list(
                instance.items.select_related('product').values(
                    'product_id', 'product__product_name', 'quantity', 'price'
                )
            )

            self.restore_fifo(instance)
            instance.items.all().delete()

            for attr, value in validated_data.items():
                setattr(instance, attr, value)

            subtotal = Decimal("0")
            touched_products = set()

            for item in items_data:
                product = item['product']
                qty = item['quantity']

                cost = self.consume_fifo(
                    product=product,
                    inventory=instance.inventory,
                    sale=instance,
                    qty=qty
                )

                SaleItem.objects.create(
                    sale=instance,
                    product=product,
                    quantity=qty,
                    price=cost / qty
                )

                subtotal += cost
                touched_products.add(product)

            instance.subtotal = subtotal
            instance.total = subtotal - instance.discount
            instance.save()

            old_product_ids = {i['product_id'] for i in old_items}
            new_product_ids = {p.id for p in touched_products}
            all_ids = old_product_ids | new_product_ids

            for product in Product.objects.filter(id__in=all_ids):
                Ledger.recalculate_product_quantity(product)

            self.record_history(
                sale=instance,
                user=user,
                old_items=old_items,
                new_items=list(instance.items.values()),
                action="UPDATED",
                old_instance=old_instance
            )

        return instance


# ==============================================================
# SALE PAYMENT
# ==============================================================
class SalePaymentSerializer(serializers.ModelSerializer):
    sale_total = serializers.DecimalField(
        source='sale.total', max_digits=14, decimal_places=2, read_only=True
    )

    class Meta:
        model = SalePayment
        fields = [
            'id',
            'sale',
            'sale_total',
            'payment_date',
            'amount_paid',
            'payment_method',
            'created_at',
            'updated_at',
        ]

    def validate(self, attrs):
        sale = attrs.get('sale') or getattr(self.instance, 'sale', None)
        amount_paid = attrs.get('amount_paid') or getattr(self.instance, 'amount_paid', None)

        if not sale:
            raise serializers.ValidationError("Sale is required.")

        if sale.payment_status == Sale.PaymentStatus.PENDING:
            raise serializers.ValidationError(
                "Payments are not allowed because this sale is in PENDING status."
            )

        already_paid = sum(
            p.amount_paid for p in sale.payments.all()
            if not self.instance or p.id != self.instance.id
        )

        if amount_paid is not None and amount_paid > (sale.total - already_paid):
            raise serializers.ValidationError(
                "Paid amount exceeds remaining sale balance."
            )

        return attrs

    def create(self, validated_data):
        sale = validated_data['sale']
        amount_paid = validated_data['amount_paid']
        total_paid = sum(p.amount_paid for p in sale.payments.all()) + amount_paid
        remaining = sale.total - total_paid

        payment = super().create(validated_data)

        # Sync parent status
        sale.payment_status = (
            Sale.PaymentStatus.FULL if remaining <= 0
            else Sale.PaymentStatus.PARTIAL
        )
        sale.save(update_fields=['payment_status'])

        return payment

    def update(self, instance, validated_data):
        sale = validated_data.get('sale', instance.sale)
        amount_paid = validated_data.get('amount_paid', instance.amount_paid)

        total_paid = sum(
            p.amount_paid for p in sale.payments.all() if p.id != instance.id
        ) + amount_paid
        remaining = sale.total - total_paid

        instance.amount_paid = amount_paid
        instance.remaining_amount = remaining
        instance.payment_method = validated_data.get('payment_method', instance.payment_method)
        instance.payment_date = validated_data.get('payment_date', instance.payment_date)
        instance.payment_status = (
            SalePayment.PaymentStatus.FULL if remaining <= 0
            else SalePayment.PaymentStatus.PARTIAL
        )
        instance.save()

        sale.payment_status = instance.payment_status
        sale.payment_method = instance.payment_method
        sale.save(update_fields=['payment_status', 'payment_method'])

        return instance


# ==============================================================
# SALE DETAIL (read-only)
# ==============================================================
class SaleDetailSerializer(serializers.ModelSerializer):
    customer_name = serializers.CharField(source='customer.name', read_only=True)
    inventory_name = serializers.CharField(source='inventory.inventory_name', read_only=True)

    items = SaleItemSerializer(many=True, read_only=True)
    payments = SalePaymentSerializer(many=True, read_only=True)

    remaining_amount = serializers.SerializerMethodField()

    class Meta:
        model = Sale
        fields = [
            'id',
            'customer',
            'customer_name',
            'inventory',
            'inventory_name',
            'sale_date',
            'payment_status',
            'subtotal',
            'discount',
            'total',
            'items',
            'remaining_amount',
            'payments',
            'created_at',
            'updated_at'
        ]

    def get_remaining_amount(self, obj):
        total_paid = sum(payment.amount_paid for payment in obj.payments.all())
        remaining = obj.total - total_paid

        return remaining