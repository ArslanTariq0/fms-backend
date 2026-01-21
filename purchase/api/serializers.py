from rest_framework import serializers
from purchase.models import Purchase, PurchaseItem,PurchasePayment
from product.models import Product
from supplier.models import Supplier
from inventory.models import Inventory,InventoryLedger
from history.models import PurchaseHistory
from django.db import transaction
from decimal import Decimal
from django.core.validators import MinValueValidator

class PurchaseItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source='product.product_name', read_only=True)
    
    class Meta:
        model = PurchaseItem
        fields = ['id', 'product', 'product_name', 'quantity', 'price']


class PurchaseSerializer(serializers.ModelSerializer):
    items = PurchaseItemSerializer(many=True)
    supplier_name = serializers.CharField(source='supplier.name', read_only=True)
    inventory_name = serializers.CharField(source='inventory.inventory_name', read_only=True)

    class Meta:
        model = Purchase
        fields = [
            'id',
            'supplier', 'supplier_name',
            'inventory', 'inventory_name',
            'purchase_date',
            'payment_method', 'payment_status',
            'subtotal', 'discount', 'total',
            'items',
            'created_at', 'updated_at'
        ]
        read_only_fields = [
            'subtotal', 'total',
            'supplier_name', 'inventory_name',
            'created_at', 'updated_at'
        ]

    # ==============================
    # HISTORY RECORDING
    # ==============================
class PurchaseSerializer(serializers.ModelSerializer):
    items = PurchaseItemSerializer(many=True)
    supplier_name = serializers.CharField(source='supplier.name', read_only=True)
    inventory_name = serializers.CharField(source='inventory.inventory_name', read_only=True)

    class Meta:
        model = Purchase
        fields = [
            'id',
            'supplier', 'supplier_name',
            'inventory', 'inventory_name',
            'purchase_date',
            'payment_method', 'payment_status',
            'subtotal', 'discount', 'total',
            'items',
            'created_at', 'updated_at'
        ]
        read_only_fields = [
            'subtotal', 'total',
            'supplier_name', 'inventory_name',
            'created_at', 'updated_at'
        ]

    # ==============================
    # HISTORY RECORDING
    # ==============================
    def record_history(self, purchase, user, old_items=None, new_instance=None, action="CREATED", old_instance=None):
        """
        old_items: pre-fetched list of old items (before update)
        new_instance: Purchase instance after update/create
        old_instance: optional full instance for other fields
        """
        # Capture new items
        new_items = [
            {
                "product_id": i.product.id,
                "product_name": i.product.product_name,
                "quantity": i.quantity,
                "price": float(i.price)
            }
            for i in new_instance.items.all()
        ] if new_instance else None

        PurchaseHistory.objects.create(
            purchase=purchase,
            performed_by=user,
            action=action,
            old_supplier=old_instance.supplier_id if old_instance else None,
            new_supplier=new_instance.supplier_id,
            old_inventory=old_instance.inventory_id if old_instance else None,
            new_inventory=new_instance.inventory_id,
            old_purchase_date=old_instance.purchase_date if old_instance else None,
            new_purchase_date=new_instance.purchase_date,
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
            change_description=f"Purchase {action.lower()}"
        )

    # ==============================
    # CREATE PURCHASE
    # ==============================
    def create(self, validated_data):
        request = self.context.get('request')
        user = request.user if request and request.user.is_authenticated else None
        items_data = validated_data.pop('items')

        with transaction.atomic():
            purchase = Purchase.objects.create(**validated_data)
            subtotal = Decimal("0")

            for item in items_data:
                product = item['product']
                qty = item['quantity']
                price = item.get('price') or product.product_price

                PurchaseItem.objects.create(
                    purchase=purchase,
                    product=product,
                    quantity=qty,
                    price=price
                )

                # 🔥 INVENTORY LEDGER (PURCHASE)
                InventoryLedger.objects.create(
                    product=product,
                    purchase=purchase,
                    transaction_type=InventoryLedger.TransactionType.PURCHASE,
                    quantity=qty,
                    unit_price=price,
                    remaining_quantity=qty,
                    total_price=qty * price
                )

                subtotal += qty * price

            purchase.subtotal = subtotal
            purchase.total = subtotal - purchase.discount
            purchase.save(update_fields=['subtotal', 'total'])

            self.record_history(
                purchase,
                user,
                old_items=None,
                new_instance=purchase,
                action="CREATED"
            )

        return purchase

    # ==============================
    # UPDATE PURCHASE (SAFE)
    # ==============================
    def update(self, instance, validated_data):
        request = self.context.get('request')
        user = request.user if request and request.user.is_authenticated else None
        items_data = validated_data.pop('items', None)

        # 🚫 BLOCK UPDATE IF USED IN SALES
        if InventoryLedger.objects.filter(
            purchase=instance,
            transaction_type=InventoryLedger.TransactionType.SALE
        ).exists():
            raise serializers.ValidationError(
                "Cannot update purchase because stock from this purchase has already been sold."
            )

        with transaction.atomic():
            # Snapshot old items **from DB** before any deletion
            old_items_snapshot = [
                {
                    "product_id": item.product.id,
                    "product_name": item.product.product_name,
                    "quantity": item.quantity,
                    "price": float(item.price)
                }
                for item in PurchaseItem.objects.filter(purchase=instance).select_related('product')
            ]

            old_instance = Purchase.objects.get(pk=instance.pk)

            # Update simple fields
            for attr, value in validated_data.items():
                setattr(instance, attr, value)

            if items_data is not None:
                # Delete old items & ledger
                instance.items.all().delete()
                InventoryLedger.objects.filter(purchase=instance).delete()

                subtotal = Decimal("0")

                for item in items_data:
                    product = item['product']
                    qty = item['quantity']
                    price = item.get('price') or product.product_price

                    PurchaseItem.objects.create(
                        purchase=instance,
                        product=product,
                        quantity=qty,
                        price=price
                    )

                    InventoryLedger.objects.create(
                        product=product,
                        purchase=instance,
                        transaction_type=InventoryLedger.TransactionType.PURCHASE,
                        quantity=qty,
                        unit_price=price,
                        remaining_quantity=qty,
                        total_price=qty * price
                    )

                    subtotal += qty * price

                instance.subtotal = subtotal
                instance.total = subtotal - instance.discount

            instance.save()

            # Record history with **old items snapshot**
            self.record_history(
                purchase=instance,
                user=user,
                old_items=old_items_snapshot,
                new_instance=instance,
                action="UPDATED",
                old_instance=old_instance
            )

        return instance

class PurchasePaymentSerializer(serializers.ModelSerializer):
    purchase_total = serializers.DecimalField(source='purchase.total', max_digits=14, decimal_places=2, read_only=True)

    class Meta:
        model = PurchasePayment
        fields = [
            'id',
            'purchase',
            'purchase_total',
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
            'purchase_total',
            'created_at',
            'updated_at',
        ]

    def validate(self, attrs):
        # Handle PATCH safely
        purchase = attrs.get('purchase') or getattr(self.instance, 'purchase', None)
        amount_paid = attrs.get('amount_paid') or getattr(self.instance, 'amount_paid', None)

        if not purchase:
            raise serializers.ValidationError("Purchase is required.")

        already_paid = sum(
            p.amount_paid for p in purchase.payments.all()
            if not self.instance or p.id != self.instance.id
        )

        if amount_paid is not None and amount_paid > (purchase.total - already_paid):
            raise serializers.ValidationError("Paid amount exceeds remaining purchase balance.")

        return attrs

    def create(self, validated_data):
        purchase = validated_data['purchase']
        amount_paid = validated_data['amount_paid']

        total_paid = sum(p.amount_paid for p in purchase.payments.all()) + amount_paid
        remaining = purchase.total - total_paid

        validated_data['remaining_amount'] = remaining
        validated_data['payment_status'] = (
            PurchasePayment.PaymentStatus.FULL if remaining == 0 else PurchasePayment.PaymentStatus.PARTIAL
        )

        payment = super().create(validated_data)

        # Update purchase status
        purchase.payment_status = payment.payment_status
        purchase.payment_method = payment.payment_method
        purchase.save(update_fields=['payment_status', 'payment_method'])

        return payment

    def update(self, instance, validated_data):
        purchase = validated_data.get('purchase', instance.purchase)
        amount_paid = validated_data.get('amount_paid', instance.amount_paid)

        total_paid = sum(p.amount_paid for p in purchase.payments.all() if p.id != instance.id) + amount_paid
        remaining = purchase.total - total_paid

        instance.amount_paid = amount_paid
        instance.remaining_amount = remaining
        instance.payment_method = validated_data.get('payment_method', instance.payment_method)
        instance.payment_date = validated_data.get('payment_date', instance.payment_date)
        instance.payment_status = (
            PurchasePayment.PaymentStatus.FULL if remaining == 0 else PurchasePayment.PaymentStatus.PARTIAL
        )
        instance.save()

        # Update purchase
        purchase.payment_status = instance.payment_status
        purchase.payment_method = instance.payment_method
        purchase.save(update_fields=['payment_status', 'payment_method'])

        return instance
