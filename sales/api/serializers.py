# sales/api/serializers.py
from rest_framework import serializers
from sales.models import Sale, SaleItem,SalePayment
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

    class Meta:
        model = Sale
        fields = [
            'id',
            'customer', 'customer_name',
            'inventory', 'inventory_name',
            'sale_date',
            'payment_method', 'payment_status',
            'subtotal', 'discount', 'total',
            'items',
            'created_at', 'updated_at'
        ]
        read_only_fields = [
            'subtotal', 'total',
            'customer_name', 'inventory_name',
            'created_at', 'updated_at'
        ]

    # ==============================
    # FIFO CONSUMPTION (FROM PURCHASE LEDGER)
    # ==============================
    def consume_fifo(self, product, inventory, sale, qty):
        remaining = qty
        total_cost = Decimal("0")

        batches = (
            Ledger.objects
            .select_for_update()
            .filter(
                product=product,
                inventory=inventory,
                quantity__gt=0,  # PURCHASE only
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
                quantity=-take,  # SALE
                unit_price=batch.unit_price,
                total_price=take * batch.unit_price,
                remaining_quantity=0
            )

            total_cost += take * batch.unit_price
            remaining -= take

        if remaining > 0:
            raise serializers.ValidationError(
                f"Insufficient stock for {product.product_name}"
            )

        return total_cost

    # ==============================
    # RESTORE FIFO (ON UPDATE)
    # ==============================
    def restore_fifo(self, sale):
        sale_ledgers = Ledger.objects.filter(sale=sale)

        for entry in sale_ledgers:
            qty_to_restore = abs(entry.quantity)

            batches = (
                Ledger.objects
                .filter(
                    product=entry.product,
                    inventory=entry.inventory,
                    quantity__gt=0
                )
                .order_by('-id')  # LIFO restore
            )

            for batch in batches:
                if qty_to_restore <= 0:
                    break
                batch.remaining_quantity += qty_to_restore
                batch.save(update_fields=['remaining_quantity'])
                qty_to_restore = 0

        sale_ledgers.delete()

    # ==============================
    # SERIALIZE ITEMS (dicts only)
    # ==============================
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

    # ==============================
    # HISTORY RECORDING
    # ==============================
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
            old_payment_method=old_instance.payment_method if old_instance else None,
            new_payment_method=sale.payment_method,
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

    # ==============================
    # CREATE SALE
    # ==============================
    def create(self, validated_data):
        request = self.context.get('request')
        user = request.user if request and request.user.is_authenticated else None
        items_data = validated_data.pop('items')

        with transaction.atomic():
            sale = Sale.objects.create(**validated_data)
            subtotal = Decimal("0")

            for item in items_data:
                product = item['product']
                qty = item['quantity']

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
                    price=cost / qty
                )

                subtotal += cost

            sale.subtotal = subtotal
            sale.total = subtotal - sale.discount
            sale.save(update_fields=['subtotal', 'total'])

            self.record_history(
                sale=sale,
                user=user,
                old_items=None,
                new_items=list(sale.items.values()),
                action="CREATED",
                old_instance=None
            )

        return sale

    # ==============================
    # UPDATE SALE
    # ==============================
    def update(self, instance, validated_data):
        request = self.context.get('request')
        user = request.user if request and request.user.is_authenticated else None
        items_data = validated_data.pop('items')

        with transaction.atomic():
            old_instance = Sale.objects.get(pk=instance.pk)
            old_items = list(
                instance.items.select_related('product').values(
                    'product_id', 'product__product_name', 'quantity', 'price'
                )
            )

            # Restore stock from previous sale
            self.restore_fifo(instance)

            # Delete old items
            instance.items.all().delete()

            # Update sale fields
            for attr, value in validated_data.items():
                setattr(instance, attr, value)

            subtotal = Decimal("0")

            # Re-apply FIFO for new items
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

            instance.subtotal = subtotal
            instance.total = subtotal - instance.discount
            instance.save()

            # Record history
            self.record_history(
                sale=instance,
                user=user,
                old_items=old_items,
                new_items=list(instance.items.values()),
                action="UPDATED",
                old_instance=old_instance
            )

        return instance



class SalePaymentSerializer(serializers.ModelSerializer):
    sale_total = serializers.DecimalField(source='sale.total',max_digits=14,decimal_places=2,read_only=True)

    class Meta:
        model = SalePayment
        fields = [
            'id',
            'sale',
            'sale_total',
            'payment_date',
            'amount_paid',
            'remaining_amount',
            'payment_status',
            'payment_method',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'remaining_amount',
            'payment_status',
            'sale_total',
            'created_at',
            'updated_at',
        ]

    def validate(self, attrs):
        # Handle POST + PATCH safely
        sale = attrs.get('sale') or getattr(self.instance, 'sale', None)
        amount_paid = attrs.get('amount_paid') or getattr(self.instance, 'amount_paid', None)

        if not sale:
            raise serializers.ValidationError("Sale is required.")

        # 🚫 BLOCK payments if sale is PENDING
        if sale.payment_status == Sale.PaymentStatus.PENDING:
            raise serializers.ValidationError(
                "Payments are not allowed because this sale is in PENDING status."
            )

        # Total already paid (exclude current instance on PATCH)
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

        validated_data['remaining_amount'] = remaining
        validated_data['payment_status'] = (
            SalePayment.PaymentStatus.FULL if remaining == 0
            else SalePayment.PaymentStatus.PARTIAL
        )

        payment = super().create(validated_data)
        sale.payment_status = payment.payment_status
        sale.payment_method = payment.payment_method

        sale.save(update_fields=['payment_status', 'payment_method'])
        
        
        return payment

    def update(self, instance, validated_data):
        sale = validated_data.get('sale', instance.sale)
        amount_paid = validated_data.get('amount_paid', instance.amount_paid)

        total_paid = sum(p.amount_paid for p in sale.payments.all() if p.id != instance.id) + amount_paid
        remaining = sale.total - total_paid

        instance.amount_paid = amount_paid
        instance.remaining_amount = remaining
        instance.payment_method = validated_data.get('payment_method', instance.payment_method)
        instance.payment_date = validated_data.get('payment_date', instance.payment_date)
        instance.payment_status = (
            SalePayment.PaymentStatus.FULL if remaining == 0 else SalePayment.PaymentStatus.PARTIAL
        )
        instance.save()

        # Update sale
        sale.payment_status = instance.payment_status
        sale.payment_method = instance.payment_method
        sale.save(update_fields=['payment_status', 'payment_method'])

        return instance


class SaleDetailSerializer(serializers.ModelSerializer):
    customer_name = serializers.CharField(source='customer.name', read_only=True)
    inventory_name = serializers.CharField(source='inventory.inventory_name', read_only=True)

    items = SaleItemSerializer(many=True, read_only=True)
    payments = SalePaymentSerializer(many=True, read_only=True)

    reaming_amount = serializers.SerializerMethodField()

    class Meta:
        model = Sale
        fields = [
            'id',
            'customer',
            'customer_name',
            'inventory',
            'inventory_name',
            'sale_date',
            'payment_method',
            'payment_status',
            'subtotal',
            'discount',
            'total',
            'items',
            'reaming_amount',  # ✅ added BEFORE payments (as you showed)
            'payments',
            'created_at',
            'updated_at'
        ]
    def get_reaming_amount(self, obj):
        last_payment = obj.payments.order_by('-created_at').first()

        if last_payment:
            return [last_payment.remaining_amount]

        # Optional behavior if NO payments exist:
        # return [obj.total]
        return []
