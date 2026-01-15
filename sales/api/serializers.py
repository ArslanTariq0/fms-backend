# sales/api/serializers.py
from rest_framework import serializers
from sales.models import Sale, SaleItem,SalePayment
from product.models import Product
from customer.models import Customer
from django.db import transaction
from decimal import Decimal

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
            'customer_name','inventory_name'
        ]



    def create(self, validated_data):
        items_data = validated_data.pop('items')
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

            sale_item = SaleItem.objects.create(
                sale=sale,
                product=product,
                quantity=qty,
                price=price
            )

            subtotal += sale_item.quantity * sale_item.price
            product.quantity -= qty
            product.save(update_fields=['quantity'])

        sale.subtotal = subtotal
        sale.total = subtotal - sale.discount
        sale.save(update_fields=['subtotal', 'total'])

        return sale

    def update(self, instance, validated_data):
        items_data = validated_data.pop('items', None)

        with transaction.atomic():

            for attr, value in validated_data.items():
                setattr(instance, attr, value)

            if items_data is not None:
                for old_item in instance.items.all():
                    product = old_item.product
                    product.quantity += old_item.quantity
                    product.save(update_fields=['quantity'])

                instance.items.all().delete()
                subtotal = 0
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

                    subtotal += sale_item.quantity * sale_item.price
                    product.quantity -= qty
                    product.save(update_fields=['quantity'])

                instance.subtotal = subtotal
                instance.total = subtotal - instance.discount

            instance.save()
            return instance
        


class SalePaymentSerializer(serializers.ModelSerializer):
    sale_total = serializers.DecimalField(source='sale.total',max_digits=14,decimal_places=2,read_only=True)
    customer_name = serializers.CharField(source='customer.name',read_only=True)

    class Meta:
        model = SalePayment
        fields = [
            'id',
            'inventory',
            'sale',
            'sale_total',
            'customer',
            'customer_name',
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
            'customer_name',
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
        customer = validated_data['customer']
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
        customer.current_balance = sum(
            s.total - sum(p.amount_paid for p in s.payments.all())
            for s in customer.sales.all()
        )
        customer.save(update_fields=['current_balance'])
        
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
