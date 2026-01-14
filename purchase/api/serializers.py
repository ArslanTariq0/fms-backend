from rest_framework import serializers
from purchase.models import Purchase, PurchaseItem,PurchasePayment
from product.models import Product
from supplier.models import Supplier
from inventory.models import Inventory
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
            'id', 'supplier', 'supplier_name', 'inventory', 'inventory_name',
            'purchase_date', 'payment_method',
            'payment_status','subtotal', 'discount', 'total', 'items',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['subtotal', 'total', 'created_at', 'updated_at',
                            'supplier_name', 'inventory_name']

    def create(self, validated_data):
        items_data = validated_data.pop('items')
        purchase = Purchase.objects.create(**validated_data)

        subtotal = 0
        with transaction.atomic():
            for item_data in items_data:
                product = item_data['product']
                qty = item_data['quantity']
                price = item_data.get('price', product.product_price)

                # Create purchase item
                purchase_item = PurchaseItem.objects.create(
                    purchase=purchase,
                    product=product,
                    quantity=qty,
                    price=price
                )

                subtotal += qty * price

                # Update stock
                product.quantity += qty
                product.save(update_fields=['quantity'])

            purchase.subtotal = subtotal
            purchase.total = subtotal - purchase.discount
            purchase.save(update_fields=['subtotal', 'total'])

        return purchase

    def update(self, instance, validated_data):
        items_data = validated_data.pop('items', None)

        with transaction.atomic():
            # Update basic fields
            for attr, value in validated_data.items():
                setattr(instance, attr, value)

            if items_data is not None:
                # Restore old stock
                for old_item in instance.items.all():
                    product = old_item.product
                    product.quantity -= old_item.quantity
                    product.save(update_fields=['quantity'])

                # Delete old items
                instance.items.all().delete()

                subtotal = 0

                # Add new items
                for item_data in items_data:
                    product = item_data['product']
                    qty = item_data['quantity']
                    price = item_data.get('price', product.product_price)

                    purchase_item = PurchaseItem.objects.create(
                        purchase=instance,
                        product=product,
                        quantity=qty,
                        price=price
                    )

                    subtotal += qty * price

                    # Update stock
                    product.quantity += qty
                    product.save(update_fields=['quantity'])

                instance.subtotal = subtotal
                instance.total = subtotal - instance.discount

            instance.save()
            return instance



class PurchasePaymentSerializer(serializers.ModelSerializer):
    purchase_total = serializers.DecimalField(source='purchase.total', max_digits=14, decimal_places=2, read_only=True)
    supplier_name = serializers.CharField(source='purchase.supplier.name', read_only=True)

    class Meta:
        model = PurchasePayment
        fields = [
            'id',
            'inventory',
            'purchase',
            'purchase_total',
            'supplier',
            'supplier_name',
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
            'supplier_name',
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
