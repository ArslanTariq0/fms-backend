from rest_framework import serializers
from purchase.models import Purchase, PurchaseItem, PurchasePayment
from product.models import Product
from supplier.models import Supplier
from inventory.models import Inventory, Ledger
from history.models import PurchaseHistory
from django.db import transaction
from decimal import Decimal
from django.db.models import F


class PurchaseItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source='product.product_name', read_only=True)
    remaining_quantity = serializers.SerializerMethodField()

    class Meta:
        model = PurchaseItem
        fields = ['id', 'product', 'product_name', 'quantity', 'price', 'remaining_quantity']

    def get_remaining_quantity(self, obj):
        ledger_row = Ledger.objects.filter(
            purchase=obj.purchase,
            product=obj.product,
            quantity__gt=0
        ).first()
        return ledger_row.remaining_quantity if ledger_row else 0


class PurchaseSerializer(serializers.ModelSerializer):
    items = PurchaseItemSerializer(many=True)
    supplier_name = serializers.CharField(source='supplier.name', read_only=True)
    inventory_name = serializers.CharField(source='inventory.inventory_name', read_only=True)
    payment_method = serializers.CharField(source='payment_method.payment_method', write_only=True, required=False)

    # Accept amount_paid from frontend on create — not a model field,
    # so write_only + required=False.  Used only when status is PARTIAL.
    amount_paid = serializers.DecimalField(
        max_digits=14, decimal_places=2,
        required=False, write_only=True
    )

    class Meta:
        model = Purchase
        fields = [
            'id',
            'supplier', 'supplier_name',
            'inventory', 'inventory_name',
            'purchase_date',
            'payment_method', 'payment_status',
            'subtotal', 'discount', 'total',
            'amount_paid',                          # write-only, not returned
            'items',
            'created_at', 'updated_at'
        ]
        read_only_fields = [
            'subtotal', 'total',
            'supplier_name', 'inventory_name',
            'created_at', 'updated_at'
        ]

    # ----------------------------------------------------------
    # VALIDATION
    # ----------------------------------------------------------
    def validate(self, attrs):
        status = attrs.get('payment_status')
        amount_paid = attrs.get('amount_paid')

        # PARTIAL requires amount_paid from the frontend
        if status == Purchase.PaymentStatus.PARTIAL and not amount_paid:
            raise serializers.ValidationError(
                {"amount_paid": "amount_paid is required when payment_status is PARTIAL."}
            )

        # amount_paid must be positive when provided
        if amount_paid is not None and amount_paid <= 0:
            raise serializers.ValidationError(
                {"amount_paid": "amount_paid must be greater than zero."}
            )

        return attrs

    # ----------------------------------------------------------
    # AUTO-CREATE PAYMENT HELPER
    # ----------------------------------------------------------
    def _create_payment_if_needed(self, purchase, amount_paid_input,payment_status,payment_method):

        if payment_status == Purchase.PaymentStatus.PENDING:
            return                                  # no payment at all

        # Determine the actual amount to pay
        if payment_status == Purchase.PaymentStatus.FULL:
            actual_paid = purchase.total            # force full amount
        else:                                       # PARTIAL
            actual_paid = amount_paid_input

        remaining = purchase.total - actual_paid

        # Derive the correct statuses from the math, not from user input
        if remaining <= 0:
            pay_status = Purchase.PaymentStatus.FULL
        else:
            pay_status = Purchase.PaymentStatus.PARTIAL

        PurchasePayment.objects.create(
            purchase=purchase,
            payment_date=purchase.purchase_date,    # same date as purchase
            amount_paid=actual_paid,
            payment_method=payment_method.get('payment_method')
        )

        # Correct the parent purchase status to match reality
        purchase.payment_status = pay_status
        purchase.save(update_fields=['payment_status'])

    # ----------------------------------------------------------
    # HISTORY
    # ----------------------------------------------------------
    def record_history(self, purchase, user, old_items=None,
                       new_instance=None, action="CREATED", old_instance=None):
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
            old_supplier=old_instance.supplier.id if old_instance else None,
            new_supplier=new_instance.supplier.id,
            old_inventory=old_instance.inventory.id if old_instance else None,
            new_inventory=new_instance.inventory.id,
            old_purchase_date=old_instance.purchase_date if old_instance else None,
            new_purchase_date=new_instance.purchase_date,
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

    # ----------------------------------------------------------
    # CREATE PURCHASE
    # ----------------------------------------------------------
    def create(self, validated_data):
        request = self.context.get('request')
        user = request.user if request and request.user.is_authenticated else None

        items_data = validated_data.pop('items')
        amount_paid_input = validated_data.pop('amount_paid', None)
        payment_method = validated_data.pop('payment_method', None)

        with transaction.atomic():
            purchase = Purchase.objects.create(**validated_data)
            subtotal = Decimal("0")
            touched_products = set()

            for item in items_data:
                product = item['product']
                qty = item['quantity']
                price = item.get('price') or product.product_price

                touched_products.add(product)

                PurchaseItem.objects.create(
                    purchase=purchase,
                    product=product,
                    quantity=qty,
                    price=price
                )

                Ledger.objects.create(
                    inventory=purchase.inventory,
                    product=product,
                    purchase=purchase,
                    quantity=qty,
                    unit_price=price,
                    total_price=qty * price,
                    remaining_quantity=qty
                )

                subtotal += qty * price

            purchase.subtotal = subtotal
            purchase.total = subtotal - purchase.discount
            purchase.save(update_fields=['subtotal', 'total'])

            # --- AUTO PAYMENT (runs AFTER total is finalised) ---
            self._create_payment_if_needed(purchase, amount_paid_input,validated_data.get('payment_status'),payment_method)

            for product in touched_products:
                Ledger.recalculate_product_quantity(product)

            self.record_history(
                purchase=purchase,
                user=user,
                old_items=None,
                new_instance=purchase,
                action="CREATED"
            )

        return purchase

    # ----------------------------------------------------------
    # UPDATE PURCHASE (SAFE — no auto-payment on update)
    # ----------------------------------------------------------
    def update(self, instance, validated_data):
        request = self.context.get('request')
        user = request.user if request and request.user.is_authenticated else None
        items_data = validated_data.pop('items', None)
        validated_data.pop('amount_paid', None)         # ignored on update

        if Ledger.objects.filter(
            purchase=instance,
            remaining_quantity__lt=F('quantity')
        ).exists():
            raise serializers.ValidationError(
                "Cannot update purchase because stock from this purchase has already been sold."
            )

        with transaction.atomic():
            old_items_snapshot = [
                {
                    "product_id": i.product.id,
                    "product_name": i.product.product_name,
                    "quantity": i.quantity,
                    "price": float(i.price)
                }
                for i in instance.items.select_related('product')
            ]

            old_instance = Purchase.objects.get(pk=instance.pk)
            touched_products = set()

            for item in instance.items.select_related('product'):
                touched_products.add(item.product)

            for attr, value in validated_data.items():
                setattr(instance, attr, value)

            if items_data is not None:
                instance.items.all().delete()
                Ledger.objects.filter(purchase=instance).delete()

                subtotal = Decimal("0")

                for item in items_data:
                    product = item['product']
                    qty = item['quantity']
                    price = item.get('price') or product.product_price

                    touched_products.add(product)

                    PurchaseItem.objects.create(
                        purchase=instance,
                        product=product,
                        quantity=qty,
                        price=price
                    )

                    Ledger.objects.create(
                        inventory=instance.inventory,
                        product=product,
                        purchase=instance,
                        quantity=qty,
                        unit_price=price,
                        total_price=qty * price,
                        remaining_quantity=qty
                    )

                    subtotal += qty * price

                instance.subtotal = subtotal
                instance.total = subtotal - instance.discount

            instance.save()

            for product in touched_products:
                Ledger.recalculate_product_quantity(product)

            self.record_history(
                purchase=instance,
                user=user,
                old_items=old_items_snapshot,
                new_instance=instance,
                action="UPDATED",
                old_instance=old_instance
            )

        return instance


# ==============================================================
# PURCHASE PAYMENT
# ==============================================================
class PurchasePaymentSerializer(serializers.ModelSerializer):
    purchase_total = serializers.DecimalField(
        source='purchase.total', max_digits=14, decimal_places=2, read_only=True
    )

    class Meta:
        model = PurchasePayment
        fields = [
            'id',
            'purchase',
            'purchase_total',
            'payment_date',
            'amount_paid',
            'payment_method',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'purchase_total',
            'created_at',
            'updated_at',
        ]

    def validate(self, attrs):
        purchase = attrs.get('purchase') or getattr(self.instance, 'purchase', None)
        amount_paid = attrs.get('amount_paid') or getattr(self.instance, 'amount_paid', None)

        if not purchase:
            raise serializers.ValidationError("Purchase is required.")

        if purchase.payment_status == Purchase.PaymentStatus.PENDING:
            raise serializers.ValidationError(
                "Payments are not allowed because this purchase is in PENDING status."
            )

        already_paid = sum(
            p.amount_paid for p in purchase.payments.all()
            if not self.instance or p.id != self.instance.id
        )

        if amount_paid is not None and amount_paid > (purchase.total - already_paid):
            raise serializers.ValidationError(
                "Paid amount exceeds remaining purchase balance."
            )

        return attrs

    def create(self, validated_data):
        purchase = validated_data['purchase']
        amount_paid = validated_data['amount_paid']

        total_paid = sum(p.amount_paid for p in purchase.payments.all()) + amount_paid
        remaining = purchase.total - total_paid

        validated_data['payment_status'] = (
            PurchasePayment.PaymentStatus.FULL if remaining <= 0
            else PurchasePayment.PaymentStatus.PARTIAL
        )

        payment = super().create(validated_data)

        # Sync parent status
        purchase.payment_status = payment.payment_status
        purchase.payment_method = payment.payment_method
        purchase.save(update_fields=['payment_status', 'payment_method'])

        return payment

    def update(self, instance, validated_data):
        purchase = validated_data.get('purchase', instance.purchase)
        amount_paid = validated_data.get('amount_paid', instance.amount_paid)

        total_paid = sum(
            p.amount_paid for p in purchase.payments.all() if p.id != instance.id
        ) + amount_paid
        remaining = purchase.total - total_paid

        instance.amount_paid = amount_paid
        instance.remaining_amount = remaining
        instance.payment_method = validated_data.get('payment_method', instance.payment_method)
        instance.payment_date = validated_data.get('payment_date', instance.payment_date)
        instance.payment_status = (
            PurchasePayment.PaymentStatus.FULL if remaining <= 0
            else PurchasePayment.PaymentStatus.PARTIAL
        )
        instance.save()

        purchase.payment_status = instance.payment_status
        purchase.payment_method = instance.payment_method
        purchase.save(update_fields=['payment_status', 'payment_method'])

        return instance


# ==============================================================
# PURCHASE DETAIL (read-only)
# ==============================================================
class PurchaseDetailSerializer(serializers.ModelSerializer):
    supplier_name = serializers.CharField(source='supplier.name', read_only=True)
    inventory_name = serializers.CharField(source='inventory.inventory_name', read_only=True)
    items = PurchaseItemSerializer(many=True, read_only=True)
    payments = PurchasePaymentSerializer(many=True, read_only=True)
    remaining_amount = serializers.SerializerMethodField()

    class Meta:
        model = Purchase
        fields = [
            'id',
            'supplier',
            'supplier_name',
            'inventory',
            'inventory_name',
            'purchase_date',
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