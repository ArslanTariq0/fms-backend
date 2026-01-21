# sales/api/serializers.py
from rest_framework import serializers
from sales.models import Sale, SaleItem,SalePayment
from product.models import Product
from customer.models import Customer
from django.db import transaction
from decimal import Decimal
from history.models import SaleHistory
from inventory.models import InventoryLedger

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
    # FIFO STOCK CONSUMPTION
    # ==============================
    def consume_fifo_stock(self, product, sale, quantity):
        remaining_qty = quantity
        total_cost = Decimal("0")

        batches = InventoryLedger.objects.select_for_update().filter(
            product=product,
            transaction_type=InventoryLedger.TransactionType.PURCHASE,
            remaining_quantity__gt=0
        ).order_by('id')

        for batch in batches:
            if remaining_qty <= 0:
                break

            consume_qty = min(batch.remaining_quantity, remaining_qty)

            # Reduce purchase batch
            batch.remaining_quantity -= consume_qty
            batch.save(update_fields=['remaining_quantity'])

            # Record SALE ledger
            InventoryLedger.objects.create(
                product=product,
                sale=sale,
                transaction_type=InventoryLedger.TransactionType.SALE,
                quantity=-consume_qty,
                unit_price=batch.unit_price,
                total_price=consume_qty * batch.unit_price,
                remaining_quantity=0
            )

            total_cost += consume_qty * batch.unit_price
            remaining_qty -= consume_qty

        if remaining_qty > 0:
            raise serializers.ValidationError(
                f"Insufficient stock for {product.product_name}"
            )

        return total_cost

    # ==============================
    # HISTORY RECORDING
    # ==============================
    def record_history(self, sale, user, old_items=None, new_instance=None, action="CREATED", old_instance=None):
        # Fetch new items fresh from DB to avoid cached related manager issues
        new_items_qs = SaleItem.objects.filter(sale=new_instance).select_related('product')
        new_items = [
            {
                "product_id": i.product.id,
                "product_name": i.product.product_name,
                "quantity": i.quantity,
                "price": float(i.price)
            }
            for i in new_items_qs
        ] if new_instance else None

        SaleHistory.objects.create(
            sale=sale,
            performed_by=user,
            action=action,
            old_customer=old_instance.customer_id if old_instance else None,
            new_customer=new_instance.customer_id,
            old_inventory=old_instance.inventory_id if old_instance else None,
            new_inventory=new_instance.inventory_id,
            old_sale_date=old_instance.sale_date if old_instance else None,
            new_sale_date=new_instance.sale_date,
            old_payment_method=old_instance.payment_method if old_instance else None,
            new_payment_method=new_instance.payment_method,
            old_payment_status=old_instance.payment_status if old_instance else None,
            new_payment_status=new_instance.payment_status,
            old_subtotal=old_instance.subtotal if old_instance else None,
            new_subtotal=new_instance.subtotal,
            old_discount=old_instance.discount if old_instance else None,
            new_discount=new_instance.discount,
            old_total=old_instance.total if old_instance else None,
            new_total=new_instance.total,
            old_items=old_items,
            new_items=new_items,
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

                # FIFO consumption
                item_cost = self.consume_fifo_stock(product=product, sale=sale, quantity=qty)

                SaleItem.objects.create(
                    sale=sale,
                    product=product,
                    quantity=qty,
                    price=item_cost / qty
                )

                subtotal += item_cost

            sale.subtotal = subtotal
            sale.total = subtotal - sale.discount
            sale.save(update_fields=['subtotal', 'total'])

            # History
            self.record_history(
                sale=sale,
                user=user,
                old_items=None,
                new_instance=sale,
                action="CREATED"
            )

        return sale

    # ==============================
    # UPDATE SALE
    # ==============================
    def update(self, instance, validated_data):
        request = self.context.get('request')
        user = request.user if request and request.user.is_authenticated else None
        items_data = validated_data.pop('items', None)

        with transaction.atomic():
            # 1️⃣ Snapshot old sale items from DB BEFORE any deletion
            old_items_snapshot = list(
                SaleItem.objects.filter(sale=instance)
                .select_related('product')
                .values('product_id', 'product__product_name', 'quantity', 'price')
            )
            old_items_snapshot = [
                {
                    "product_id": item['product_id'],
                    "product_name": item['product__product_name'],
                    "quantity": item['quantity'],
                    "price": float(item['price'])
                }
                for item in old_items_snapshot
            ]

            old_instance = Sale.objects.get(pk=instance.pk)

            # 2️⃣ Update simple fields
            for attr, value in validated_data.items():
                setattr(instance, attr, value)

            if items_data is not None:
                # 3️⃣ Delete old sale items and ledger entries
                InventoryLedger.objects.filter(
                    sale=instance,
                    transaction_type=InventoryLedger.TransactionType.SALE
                ).delete()
                SaleItem.objects.filter(sale=instance).delete()

                subtotal = Decimal("0")

                # 4️⃣ Create new sale items with FIFO consumption
                for item in items_data:
                    product = item['product']
                    qty = item['quantity']

                    item_cost = self.consume_fifo_stock(product=product, sale=instance, quantity=qty)

                    SaleItem.objects.create(
                        sale=instance,
                        product=product,
                        quantity=qty,
                        price=item_cost / qty
                    )

                    subtotal += item_cost

                instance.subtotal = subtotal
                instance.total = subtotal - instance.discount

            instance.save()

            # 5️⃣ Record history
            self.record_history(
                sale=instance,
                user=user,
                old_items=old_items_snapshot,
                new_instance=instance,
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
        # Use `attrs.get()` and fallback to `instance` for PATCH
        sale = attrs.get('sale') or getattr(self.instance, 'sale', None)
        amount_paid = attrs.get('amount_paid') or getattr(self.instance, 'amount_paid', None)

        if not sale:
            raise serializers.ValidationError("Sale is required.")

        # Total already paid excluding current payment if updating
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
