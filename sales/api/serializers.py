# sales/api/serializers.py
from rest_framework import serializers
from sales.models import Sale, SaleItem,SalePayment
from product.models import Product
from customer.models import Customer
from django.db import transaction
from decimal import Decimal
from history.models import SaleHistory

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
            'customer',
            'inventory',
            'inventory_name',
            'customer_name',
            'sale_date',
            'payment_method',
            'payment_status',
            'subtotal',
            'discount',
            'total',
            'items',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'subtotal', 'total', 'created_at', 'updated_at',
            'customer_name', 'inventory_name'
        ]

    def record_sale_history(self, sale, user, old_instance=None, new_instance=None, action="UPDATED_FIELDS"):
        """
        Record full sale history including old/new values and items snapshot.
        """
        old_items = [
            {"product_id": i.product.id, "product_name": i.product.product_name,
             "quantity": i.quantity, "price": float(i.price)}
            for i in old_instance.items.all()
        ] if old_instance else None

        new_items = [
            {"product_id": i.product.id, "product_name": i.product.product_name,
             "quantity": i.quantity, "price": float(i.price)}
            for i in new_instance.items.all()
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
            change_description=f"Sale {'created' if not old_instance else 'updated'}"
        )

    def create(self, validated_data):
        request = self.context.get('request')
        user = request.user if request and request.user.is_authenticated else None
        items_data = validated_data.pop('items')

        with transaction.atomic():
            sale = Sale.objects.create(**validated_data)
            subtotal = 0

            for item_data in items_data:
                product = item_data['product']
                qty = item_data.get('quantity', product.quantity)
                price = item_data.get('price', product.product_price)

                if qty > product.quantity:
                    raise serializers.ValidationError(
                        f"Only {product.quantity} {product.get_unit_of_measure_display()} "
                        f"available for {product.product_name}"
                    )

                SaleItem.objects.create(
                    sale=sale,
                    product=product,
                    quantity=qty,
                    price=price
                )

                subtotal += qty * price
                product.quantity -= qty
                product.save(update_fields=['quantity'])

            sale.subtotal = subtotal
            sale.total = subtotal - sale.discount
            sale.save(update_fields=['subtotal', 'total'])

            # Record creation history
            self.record_sale_history(sale, user, old_instance=None, new_instance=sale, action="CREATED")

        return sale

    def update(self, instance, validated_data):
        request = self.context.get('request')
        user = request.user if request and request.user.is_authenticated else None
        items_data = validated_data.pop('items', None)

        with transaction.atomic():
            # STEP 1: Capture old instance values BEFORE any changes
            old_instance = Sale.objects.get(pk=instance.pk)

            # Capture a snapshot of old items BEFORE deletion
            old_items_snapshot = [
                {
                    "product_id": item.product.id,
                    "product_name": item.product.product_name,
                    "quantity": item.quantity,
                    "price": float(item.price)
                }
                for item in old_instance.items.all()
            ]

            # STEP 2: Update simple fields
            for attr, value in validated_data.items():
                setattr(instance, attr, value)

            # STEP 3: Handle items
            if items_data is not None:
                # Restore product quantities for old items
                for old_item in instance.items.all():
                    old_item.product.quantity += old_item.quantity
                    old_item.product.save(update_fields=['quantity'])

                # Delete old items
                instance.items.all().delete()

                # Create new items
                subtotal = 0
                new_items_snapshot = []
                for item_data in items_data:
                    product = item_data['product']
                    qty = item_data['quantity']
                    price = item_data.get('price', product.product_price)

                    if qty > product.quantity:
                        raise serializers.ValidationError(
                            f"Only {product.quantity} available for {product.product_name}"
                        )

                    sale_item = SaleItem.objects.create(
                        sale=instance,
                        product=product,
                        quantity=qty,
                        price=price
                    )

                    subtotal += qty * price
                    product.quantity -= qty
                    product.save(update_fields=['quantity'])

                    # Add to snapshot
                    new_items_snapshot.append({
                        "product_id": product.id,
                        "product_name": product.product_name,
                        "quantity": qty,
                        "price": float(price)
                    })

                instance.subtotal = subtotal
                instance.total = subtotal - instance.discount

            instance.save()

            # STEP 4: Record history
            SaleHistory.objects.create(
                sale=instance,
                performed_by=user,
                action="UPDATED_FIELDS",
                old_customer=old_instance.customer_id,
                new_customer=instance.customer_id,
                old_inventory=old_instance.inventory_id,
                new_inventory=instance.inventory_id,
                old_sale_date=old_instance.sale_date,
                new_sale_date=instance.sale_date,
                old_payment_method=old_instance.payment_method,
                new_payment_method=instance.payment_method,
                old_payment_status=old_instance.payment_status,
                new_payment_status=instance.payment_status,
                old_subtotal=old_instance.subtotal,
                new_subtotal=instance.subtotal,
                old_discount=old_instance.discount,
                new_discount=instance.discount,
                old_total=old_instance.total,
                new_total=instance.total,
                old_items=old_items_snapshot,
                new_items=new_items_snapshot if items_data is not None else None,
                change_description="Sale updated with items and fields",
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
