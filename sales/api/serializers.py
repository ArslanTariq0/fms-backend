from rest_framework import serializers
from sales.models import Sale, SaleItem, SalePayment
from product.models import Product
from django.db import transaction
from decimal import Decimal
from history.models import SaleHistory
from inventory.models import Ledger
from django.utils import timezone


# ===================================================================
# HELPER MIXINS
# ===================================================================
class FIFOMixin:
    """Mixin for FIFO inventory operations"""

    @staticmethod
    def consume_stock(product, inventory, sale, quantity):
        """
        Consume stock using FIFO method
        Returns: (total_cost, actual_consumed)
        Raises: ValidationError if insufficient stock
        """
        remaining = quantity
        total_cost = Decimal("0")
        consumed = 0

        batches = (
            Ledger.objects
            .select_for_update()
            .filter(
                product=product,
                inventory=inventory,
                quantity__gt=0,  # Purchase entries only
                remaining_quantity__gt=0
            )
            .order_by('id')  # FIFO order
        )

        for batch in batches:
            if remaining <= 0:
                break

            take = min(batch.remaining_quantity, remaining)
            batch.remaining_quantity -= take
            batch.save(update_fields=['remaining_quantity'])

            # Create consumption ledger entry WITH SOURCE LINK ✓
            Ledger.objects.create(
                inventory=inventory,
                product=product,
                sale=sale,
                quantity=-take,
                unit_price=batch.unit_price,
                total_price=take * batch.unit_price,
                remaining_quantity=0,
                source_purchase_ledger=batch  # ✓ CRITICAL: links back to source
            )

            total_cost += take * batch.unit_price
            consumed += take
            remaining -= take

        if remaining > 0:
            raise serializers.ValidationError({
                'items': [f"Insufficient stock for {product.product_name}. "
                          f"Available: {consumed}, Requested: {quantity}"]
            })

        return total_cost, consumed

    @staticmethod
    def restore_stock(sale):
        """
        Restore stock by reversing FIFO consumption
        Returns: Set of affected product IDs
        """
        sale_ledgers = (
            Ledger.objects
            .filter(sale=sale)
            .select_related('product', 'source_purchase_ledger')
        )
        affected_products = set()

        for entry in sale_ledgers:
            qty_to_restore = abs(entry.quantity)
            affected_products.add(entry.product.id)

            if entry.source_purchase_ledger:
                # ✓ PRECISE RESTORATION: restore to exact source batch
                source = entry.source_purchase_ledger
                source.remaining_quantity += qty_to_restore
                source.save(update_fields=['remaining_quantity'])
            else:
                # Fallback for legacy data (should not happen in new code)
                batches = (
                    Ledger.objects
                    .filter(
                        product=entry.product,
                        inventory=entry.inventory,
                        quantity__gt=0
                    )
                    .order_by('-id')  # LIFO for restoration fallback
                )
                for batch in batches:
                    if qty_to_restore <= 0:
                        break
                    batch.remaining_quantity += qty_to_restore
                    batch.save(update_fields=['remaining_quantity'])
                    qty_to_restore = 0

        sale_ledgers.delete()
        return affected_products


class HistoryMixin:
    """Mixin for history logging"""

    @staticmethod
    def serialize_items_for_history(items):
        """Convert items to dict format for history"""
        return [
            {
                "product_id": i.get('product_id') or i.get('product'),
                "product_name": i.get('product__product_name') or i.get('product_name'),
                "quantity": i.get('quantity'),
                "price": float(i.get('price', 0))
            }
            for i in items
        ]

    @staticmethod
    def log_sale_history(sale, user, old_items, new_items, action, old_instance=None):
        """Create history log entry"""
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
            change_description=f"Sale {action.lower()}"
        )


# ===================================================================
# SALE ITEM SERIALIZER
# ===================================================================
class SaleItemSerializer(serializers.ModelSerializer):
    """Serializer for individual sale items"""

    product_name = serializers.CharField(source='product.product_name', read_only=True)

    class Meta:
        model = SaleItem
        fields = ['id', 'product', 'product_name', 'quantity', 'price']
        read_only_fields = ['id', 'product_name']

    def validate_quantity(self, value):
        """Ensure quantity is positive"""
        if value <= 0:
            raise serializers.ValidationError("Quantity must be greater than zero.")
        return value

    def validate_price(self, value):
        """Ensure price is non-negative"""
        if value < 0:
            raise serializers.ValidationError("Price cannot be negative.")
        return value


# ===================================================================
# SALE SERIALIZER (CREATE/UPDATE)
# ===================================================================
class SaleSerializer(FIFOMixin, HistoryMixin, serializers.ModelSerializer):
    """
    Main serializer for creating and updating sales
    Handles FIFO inventory consumption and automatic payment creation
    """

    items = SaleItemSerializer(many=True)
    customer_name = serializers.CharField(source='customer.name', read_only=True)
    inventory_name = serializers.CharField(source='inventory.inventory_name', read_only=True)

    # Optional fields for automatic payment creation
    amount_paid = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        required=False,
        write_only=True,
    )
    payment_method = serializers.ChoiceField(
        choices=SalePayment.PaymentMethod.choices,
        required=False,
        write_only=True
    )
    paid_amount = serializers.SerializerMethodField(read_only=True)
    method_of_payment = serializers.SerializerMethodField(read_only=True)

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
            'created_at', 'updated_at'
        ]
        read_only_fields = [
            'id', 'subtotal', 'total',
            'customer_name', 'inventory_name',
            'created_at', 'updated_at'
        ]

    def validate(self, attrs):
        """Validate sale data"""
        payment_status = attrs.get('payment_status')
        payment_method = attrs.get('payment_method')
        amount_paid = attrs.get('amount_paid')
        items = attrs.get('items', [])
        discount = attrs.get('discount', Decimal('0'))

        # Validate items exist
        if not items:
            raise serializers.ValidationError({
                'items': 'At least one item is required.'
            })

        # Validate discount
        if discount < 0:
            raise serializers.ValidationError({
                'discount': 'Discount cannot be negative.'
            })

        # Calculate estimated total to validate amount_paid
        estimated_subtotal = sum(
            Decimal(str(item.get('quantity', 0))) * Decimal(str(item.get('price', 0)))
            for item in items
        )
        # 🚫 Discount cannot exceed subtotal
        if discount > estimated_subtotal:
            raise serializers.ValidationError({
                'discount': f'Discount (Rs.{discount}) cannot be greater than subtotal (Rs.{estimated_subtotal}).'
            })
        estimated_total = max(estimated_subtotal - discount, Decimal('0'))

        if estimated_total == 0:
            raise serializers.ValidationError({
            '__all__': 'Cannot create a sale with total amount of zero.'
            })

        # Validate partial payment
        if payment_status == Sale.PaymentStatus.PARTIAL:
            if not amount_paid:
                raise serializers.ValidationError({
                    'amount_paid': 'Amount paid is required for PARTIAL payment status.'
                })
            if amount_paid <= 0:
                raise serializers.ValidationError({
                    'amount_paid': 'Amount paid must be greater than zero.'
                })
            if amount_paid >= estimated_total:
                raise serializers.ValidationError({
                    'amount_paid': f'Amount paid (Rs.{amount_paid}) must be less than total (Rs.{estimated_total}) for PARTIAL payment status.'
                })

        # Validate amount_paid doesn't exceed total (for all statuses)
        if amount_paid and amount_paid > estimated_total:
            raise serializers.ValidationError({
                'amount_paid': f'Amount paid (Rs.{amount_paid}) cannot exceed total amount (Rs.{estimated_total}).'
            })

        # Validate full payment
        if payment_status == Sale.PaymentStatus.FULL and amount_paid:
            if amount_paid != estimated_total:
                raise serializers.ValidationError({
                    'amount_paid': f'For FULL payment status, amount paid must equal total (Rs.{estimated_total}). '
                                   f'Either set amount_paid to {estimated_total} or use PARTIAL status.'
                })
            
        # PARTIAL
        if payment_status == Sale.PaymentStatus.PARTIAL:
            if not payment_method:
                raise serializers.ValidationError({
                    'payment_method': 'Payment method is required for PARTIAL payment.'
                })

        # FULL
        if payment_status == Sale.PaymentStatus.FULL:
            if not payment_method:
                raise serializers.ValidationError({
                    'payment_method': 'Payment method is required for FULL payment.'
                })
           

        return attrs
    def get_paid_amount(self, obj):
        payment = obj.payments.order_by('-id').first()
        return payment.amount_paid if payment else None


    def get_method_of_payment(self, obj):
        payment = obj.payments.order_by('-id').first()
        return payment.payment_method if payment else None

    def _create_automatic_payment(self, sale, amount_paid, payment_method):
        """Create payment automatically during sale creation"""
        if sale.payment_status == Sale.PaymentStatus.PENDING:
            return

        # Determine actual amount
        if sale.payment_status == Sale.PaymentStatus.FULL:
            actual_amount = sale.total
        else:  # PARTIAL
            actual_amount = amount_paid or Decimal('0')

        if actual_amount <= 0:
            return

        # Create payment
        SalePayment.objects.create(
            sale=sale,
            payment_date=sale.sale_date,
            amount_paid=actual_amount,
            payment_method=payment_method 
        )

        # Update sale status based on actual payment
        total_paid = actual_amount
        if total_paid >= sale.total:
            sale.payment_status = Sale.PaymentStatus.FULL
        elif total_paid > 0:
            sale.payment_status = Sale.PaymentStatus.PARTIAL

        sale.save(update_fields=['payment_status'])

    def _process_sale_items(self, sale, items_data):
        subtotal = Decimal('0')
        affected_products = set()

        for item_data in items_data:
            product = item_data['product']
            quantity = item_data['quantity']
            unit_price = item_data.get('price')

            if unit_price is None:
                raise serializers.ValidationError({
                    'items': ['Each item must include a valid price.']
                })

            unit_price = Decimal(unit_price)

            cost, consumed = self.consume_stock(
                product=product,
                inventory=sale.inventory,
                sale=sale,
                quantity=quantity
            )

            SaleItem.objects.create(
                sale=sale,
                product=product,
                quantity=consumed,
                price=unit_price
            )

            subtotal += unit_price * Decimal(consumed)
            affected_products.add(product)

        return subtotal, affected_products

    @transaction.atomic
    def create(self, validated_data):
        """Create new sale with FIFO consumption"""
        request = self.context.get('request')
        user = request.user if request and hasattr(request, 'user') else None

        # Extract nested data
        items_data = validated_data.pop('items')
        amount_paid = validated_data.pop('amount_paid', None)
        payment_method = validated_data.pop('payment_method', None)

        # Create sale instance
        sale = Sale.objects.create(**validated_data)

        # Process items and get subtotal
        subtotal, affected_products = self._process_sale_items(sale, items_data)

        # Update sale totals
        sale.subtotal = subtotal
        sale.total = subtotal - sale.discount
        sale.save(update_fields=['subtotal', 'total'])

        # Create automatic payment if needed
        self._create_automatic_payment(sale, amount_paid, payment_method)

        # Recalculate product quantities
        for product in affected_products:
            Ledger.recalculate_product_quantity(product)

        # Log history
        self.log_sale_history(
            sale=sale,
            user=user,
            old_items=None,
            new_items=self.serialize_items_for_history(
                list(sale.items.values('product_id', 'product__product_name', 'quantity', 'price'))
            ),
            action="CREATED"
        )

        return sale

    @transaction.atomic
    def update(self, instance, validated_data):
        """Update existing sale with FIFO re-calculation"""

        # 🚫 BLOCK PAYMENT-RELATED UPDATES
        forbidden_fields = {'amount_paid', 'payment_method', 'payment_status'}
        attempted_fields = forbidden_fields.intersection(validated_data.keys())

        if attempted_fields:
            raise serializers.ValidationError({
                'payment': 'Payment details (amount paid, payment method, payment status) '
                        'cannot be updated from sale update.'
            })

        request = self.context.get('request')
        user = request.user if request and hasattr(request, 'user') else None

        # Store old state for history
        old_instance = Sale.objects.get(pk=instance.pk)
        old_items = list(
            instance.items.values('product_id', 'product__product_name', 'quantity', 'price')
        )

        # Extract nested data
        items_data = validated_data.pop('items', None)

        # Restore stock from previous sale
        old_products = self.restore_stock(instance)

        # Delete old items
        instance.items.all().delete()

        # Update sale fields (SAFE FIELDS ONLY)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        # Process new items
        new_products = set()
        if items_data:
            subtotal, new_products = self._process_sale_items(instance, items_data)
            instance.subtotal = subtotal
            instance.total = subtotal - instance.discount

        instance.save()

        # Recalculate quantities for all affected products
        all_affected = old_products | {p.id for p in new_products}
        for product_id in all_affected:
            try:
                product = Product.objects.get(id=product_id)
                Ledger.recalculate_product_quantity(product)
            except Product.DoesNotExist:
                pass

        # Log history
        self.log_sale_history(
            sale=instance,
            user=user,
            old_items=self.serialize_items_for_history(old_items),
            new_items=self.serialize_items_for_history(
                list(instance.items.values('product_id', 'product__product_name', 'quantity', 'price'))
            ),
            action="UPDATED",
            old_instance=old_instance
        )

        return instance


# ===================================================================
# SALE PAYMENT SERIALIZER
# ===================================================================
class SalePaymentSerializer(serializers.ModelSerializer):
    """Serializer for sale payments (supports partial payments)"""

    sale_total = serializers.DecimalField(
        source='sale.total',
        max_digits=14,
        decimal_places=2,
        read_only=True
    )
    remaining_balance = serializers.SerializerMethodField()

    class Meta:
        model = SalePayment
        fields = [
            'id',
            'sale',
            'sale_total',
            'payment_date',
            'amount_paid',
            'payment_method',
            'remaining_balance',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'sale_total', 'remaining_balance', 'created_at', 'updated_at']

    def get_remaining_balance(self, obj):
        """Calculate remaining balance after this payment"""
        total_paid = sum(p.amount_paid for p in obj.sale.payments.all())
        return max(obj.sale.total - total_paid, Decimal('0'))

    def validate(self, attrs):
        """Validate payment data"""
        sale = attrs.get('sale') or (self.instance.sale if self.instance else None)
        amount_paid = attrs.get('amount_paid') or (self.instance.amount_paid if self.instance else None)
        payment_date = attrs.get('payment_date') or (
        self.instance.payment_date if self.instance else None
        )

        if not sale:
            raise serializers.ValidationError({'sale': 'Sale is required.'})

            # ❌ Future date not allowed
        if payment_date:
            today = timezone.localdate()
            if payment_date > today:
                raise serializers.ValidationError({
                    'payment_date': 'Payment date cannot be in the future.'
                })

        # Calculate already paid (excluding current instance)
        existing_payments = sale.payments.exclude(pk=self.instance.pk) if self.instance else sale.payments.all()
        already_paid = sum(p.amount_paid for p in existing_payments)
        remaining = sale.total - already_paid

        # Validate amount
        if amount_paid and amount_paid > remaining:
            raise serializers.ValidationError({
                'amount_paid': [f'Payment amount (Rs.{amount_paid}) exceeds remaining balance (Rs.{remaining}).']
            })

        return attrs

    def _update_sale_status(self, sale):
        """Update sale payment status based on total payments"""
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
        """Create new payment and update sale status"""
        payment = super().create(validated_data)
        self._update_sale_status(payment.sale)
        return payment

    @transaction.atomic
    def update(self, instance, validated_data):
        """Update payment and recalculate sale status"""
        payment = super().update(instance, validated_data)
        self._update_sale_status(payment.sale)
        return payment


# ===================================================================
# SALE DETAIL SERIALIZER (READ-ONLY)
# ===================================================================
class SaleDetailSerializer(serializers.ModelSerializer):
    """
    Detailed serializer for viewing complete sale information
    Includes items, payments, and calculated fields
    """

    customer_name = serializers.CharField(source='customer.name', read_only=True)
    inventory_name = serializers.CharField(source='inventory.inventory_name', read_only=True)
    items = SaleItemSerializer(many=True, read_only=True)
    payments = SalePaymentSerializer(many=True, read_only=True)

    total_paid = serializers.SerializerMethodField()
    remaining_amount = serializers.SerializerMethodField()

    class Meta:
        model = Sale
        fields = [
            'id',
            'customer', 'customer_name',
            'inventory', 'inventory_name',
            'sale_date',
            'payment_status',
            'subtotal', 'discount', 'total',
            'total_paid', 'remaining_amount',
            'items',
            'payments',
            'created_at', 'updated_at'
        ]

    def get_total_paid(self, obj):
        """Calculate total amount paid"""
        return sum(payment.amount_paid for payment in obj.payments.all())

    def get_remaining_amount(self, obj):
        """Calculate remaining balance"""
        total_paid = self.get_total_paid(obj)
        return max(obj.total - total_paid, Decimal('0'))
