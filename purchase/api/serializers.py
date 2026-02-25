from rest_framework import serializers
from purchase.models import Purchase, PurchaseItem, PurchasePayment,PurchaseAttachment
from product.models import Product
from inventory.models import Ledger
from history.models import PurchaseHistory
from django.db import transaction
from django.db.models import F
from decimal import Decimal
from django.utils import timezone

# ===================================================================
# HELPER MIXINS
# ===================================================================
class InventoryMixin:

    @staticmethod
    def create_ledger_entries(purchase, items_data):
        subtotal          = Decimal("0")
        affected_products = set()

        for item_data in items_data:
            product  = item_data["product"]
            quantity = item_data["quantity"]
            price    = Decimal(str(item_data["price"]))

            PurchaseItem.objects.create(
                purchase=purchase,
                product=product,
                quantity=quantity,
                price=price,
            )

            Ledger.objects.create(
                inventory=purchase.inventory,
                product=product,
                purchase=purchase,
                entry_type=Ledger.EntryType.PURCHASE,    # ← explicit
                quantity=quantity,
                unit_price=price,
                total_price=price * quantity,
                remaining_quantity=quantity,
            )

            subtotal += price * quantity
            affected_products.add(product)

        return subtotal, affected_products

    @staticmethod
    def delete_ledger_entries(purchase):
        entries = Ledger.objects.filter(
            purchase=purchase,
            entry_type=Ledger.EntryType.PURCHASE,        # ← explicit
        ).select_related("product")
        affected = {e.product.id for e in entries}
        entries.delete()
        return affected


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
    def log_purchase_history(purchase, user, old_items, new_items, action, old_instance=None):
        """Create history log entry"""
        PurchaseHistory.objects.create(
            purchase=purchase,
            performed_by=user,
            action=action,
            old_supplier=old_instance.supplier_id if old_instance else None,
            new_supplier=purchase.supplier_id,
            old_inventory=old_instance.inventory_id if old_instance else None,
            new_inventory=purchase.inventory_id,
            old_purchase_date=old_instance.purchase_date if old_instance else None,
            new_purchase_date=purchase.purchase_date,
            old_payment_status=old_instance.payment_status if old_instance else None,
            new_payment_status=purchase.payment_status,
            old_subtotal=float(old_instance.subtotal) if old_instance else None,
            new_subtotal=float(purchase.subtotal),
            old_discount=float(old_instance.discount) if old_instance else None,
            new_discount=float(purchase.discount),
            old_total=float(old_instance.total) if old_instance else None,
            new_total=float(purchase.total),
            old_items=old_items,
            new_items=new_items,
            change_description=f"Purchase {action.lower()}"
        )


# ===================================================================
# PURCHASE ITEM SERIALIZER
# ===================================================================
class PurchaseItemSerializer(serializers.ModelSerializer):
    """Serializer for individual purchase items"""

    product_name = serializers.CharField(source='product.product_name', read_only=True)
    remaining_quantity = serializers.SerializerMethodField()

    class Meta:
        model = PurchaseItem
        fields = ['id', 'product', 'product_name', 'quantity', 'price', 'remaining_quantity']
        read_only_fields = ['id', 'product_name', 'remaining_quantity']

    def get_remaining_quantity(self, obj):
        """Get remaining quantity from ledger"""
        ledger_row = Ledger.objects.filter(
            purchase=obj.purchase,
            product=obj.product,
            quantity__gt=0
        ).first()
        return ledger_row.remaining_quantity if ledger_row else 0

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


class PurchaseAttachmentSerializer(serializers.ModelSerializer):
    """Serializer for Purchase Attachments"""
    purchase = serializers.PrimaryKeyRelatedField(
        queryset=Purchase.objects.all(),
        required=False   # 👈 NOT required always
    )
    class Meta:
        model = PurchaseAttachment
        fields = [
            'id',
            'purchase',
            'file',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def update(self, instance, validated_data):
        file = validated_data.get('file', None)
        if file is None:
            instance.file.delete(save=False)  # remove old file
        return super().update(instance, validated_data)
    
    def validate(self, attrs):
        """
        Ensure that file is provided on creation.
        On update, file can be null/omitted.
        """
        if not self.parent and not attrs.get('purchase'):
            raise serializers.ValidationError({
                'purchase': 'This field is required.'
            })
        # Check if creating or updating
        if self.instance is None:
            # Creation: file is required
            if 'file' not in attrs or not attrs.get('file'):
                raise serializers.ValidationError({
                    'file': 'This field is required when creating an attachment.'
                })
        # Update: allow file to be null / omitted
        return attrs


# ===================================================================
# PURCHASE SERIALIZER (CREATE/UPDATE)
# ===================================================================
# purchase/serializers.py

class PurchaseSerializer(InventoryMixin, HistoryMixin, serializers.ModelSerializer):
    """
    Main serializer for creating and updating purchases
    Handles inventory ledger creation and automatic payment creation
    """

    items = serializers.JSONField(write_only=True)  # Change this to JSONField
    supplier_name = serializers.CharField(source='supplier.name', read_only=True)
    inventory_name = serializers.CharField(source='inventory.inventory_name', read_only=True)

    # Optional fields for automatic payment creation
    amount_paid = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        required=False,
        write_only=True
    )
    payment_method = serializers.ChoiceField(
        choices=PurchasePayment.PaymentMethod.choices,
        required=False,
        write_only=True
    )
    paid_amount = serializers.SerializerMethodField(read_only=True)
    method_of_payment = serializers.SerializerMethodField(read_only=True)
    invoice_number = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    attachments = PurchaseAttachmentSerializer(many=True, required=False, read_only=True)
    is_consumed = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Purchase
        fields = [
            'id',
            'supplier', 'supplier_name',
            'inventory', 'inventory_name',
            'purchase_date',
            'payment_status', 'attachments',
            'subtotal', 'discount', 'total',
            'amount_paid', 'payment_method',
            'paid_amount', 'method_of_payment',
            'invoice_number',
            'items',
            'attachments',
            'is_consumed',
            'created_at', 'updated_at'
        ]
        read_only_fields = [
            'id', 'subtotal', 'total',
            'supplier_name', 'inventory_name',
            'created_at', 'updated_at'
        ]

    def to_representation(self, instance):
        """Custom representation for read operations"""
        representation = super().to_representation(instance)
        # Add items with full details for read operations
        representation['items'] = PurchaseItemSerializer(
            instance.items.all(),
            many=True
        ).data
        return representation

    def validate_items(self, value):
        """Validate items field - handles both JSON string and parsed list"""
        # If it's a string (from FormData), parse it
        if isinstance(value, str):
            import json
            try:
                value = json.loads(value)
            except json.JSONDecodeError:
                raise serializers.ValidationError("Invalid JSON format for items")

        # Ensure it's a list
        if not isinstance(value, list):
            raise serializers.ValidationError("Items must be a list")

        if len(value) == 0:
            raise serializers.ValidationError("At least one item is required")

        # Validate each item
        for idx, item in enumerate(value):
            if not isinstance(item, dict):
                raise serializers.ValidationError(f"Item {idx} must be an object")

            # Check required fields
            if 'product' not in item:
                raise serializers.ValidationError(f"Item {idx}: product is required")
            if 'quantity' not in item:
                raise serializers.ValidationError(f"Item {idx}: quantity is required")
            if 'price' not in item:
                raise serializers.ValidationError(f"Item {idx}: price is required")

            # Validate types and values
            try:
                product_id = int(item['product'])
                quantity = int(item['quantity'])
                price = Decimal(str(item['price']))

                if quantity <= 0:
                    raise serializers.ValidationError(f"Item {idx}: quantity must be greater than zero")
                if price < 0:
                    raise serializers.ValidationError(f"Item {idx}: price cannot be negative")

                # Check if product exists
                from product.models import Product
                if not Product.objects.filter(id=product_id).exists():
                    raise serializers.ValidationError(f"Item {idx}: product with id {product_id} does not exist")

                # Update item with validated values
                item['product'] = product_id
                item['quantity'] = quantity
                item['price'] = price

            except (ValueError, TypeError) as e:
                raise serializers.ValidationError(f"Item {idx}: invalid data format - {str(e)}")

        return value

    def validate(self, attrs):
        """
        Lightweight validation.
        Heavy financial validation moved to create().
        """

        discount = attrs.get('discount')

        if discount is not None and discount < 0:
            raise serializers.ValidationError({
                'discount': 'Discount cannot be negative.'
            })

        return attrs
    def get_paid_amount(self, obj):
        payment = obj.payments.order_by('-id').first()
        return payment.amount_paid if payment else None

    def get_method_of_payment(self, obj):
        payment = obj.payments.order_by('-id').first()
        return payment.payment_method if payment else None

    def _create_automatic_payment(self, purchase, amount_paid, payment_method):
        """Create payment automatically during purchase creation"""
        if purchase.payment_status == Purchase.PaymentStatus.PENDING:
            return

        # Determine actual amount
        if purchase.payment_status == Purchase.PaymentStatus.FULL:
            actual_amount = purchase.total
        else:  # PARTIAL
            actual_amount = amount_paid or Decimal('0')

        if actual_amount <= 0:
            return

        # Create payment
        PurchasePayment.objects.create(
            purchase=purchase,
            payment_date=purchase.purchase_date,
            amount_paid=actual_amount,
            payment_method=payment_method
        )

        # Update purchase status based on actual payment
        total_paid = actual_amount
        if total_paid >= purchase.total:
            purchase.payment_status = Purchase.PaymentStatus.FULL
        elif total_paid > 0:
            purchase.payment_status = Purchase.PaymentStatus.PARTIAL

        purchase.save(update_fields=['payment_status'])

    def get_is_consumed(self, obj):
        from django.db.models import F
        return Ledger.objects.filter(
            purchase=obj,
            remaining_quantity__lt=F('quantity')
        ).exists()

    @transaction.atomic
    def create(self, validated_data):
        """Create new purchase with inventory ledger entries and attachments"""
        request = self.context.get('request')
        user = request.user if request and hasattr(request, 'user') else None

        # Extract nested data
        items_data = validated_data.pop('items')
        amount_paid = validated_data.pop('amount_paid', None)
        payment_method = validated_data.pop('payment_method', None)
        items = validated_data.get('items', [])
        # if not items :
        #     raise serializers.ValidationError({
        #         'items': 'At least one item is required.'
        #     })
        discount = validated_data.get('discount', Decimal('0'))

        estimated_subtotal = sum(
            Decimal(str(item.get('quantity', 0))) *
            Decimal(str(item.get('price', 0)))
            for item in items_data
        )

        if discount > estimated_subtotal:
            raise serializers.ValidationError({
                'discount': f'Discount (Rs.{discount}) cannot be greater than subtotal (Rs.{estimated_subtotal}).'
            })

        estimated_total = estimated_subtotal - discount

        if estimated_total <= 0:
            raise serializers.ValidationError({
                '__all__': 'Cannot create a purchase with total amount of zero.'
            })

        payment_status = validated_data.get('payment_status')

        # -------------------------------------------------
        # Payment Validation
        # -------------------------------------------------

        if payment_status == Purchase.PaymentStatus.PARTIAL:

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
                    'amount_paid': f'Amount paid must be less than total (Rs.{estimated_total}) for PARTIAL status.'
                })

        if amount_paid and amount_paid > estimated_total:
            raise serializers.ValidationError({
                'amount_paid': f'Amount paid cannot exceed total amount (Rs.{estimated_total}).'
            })

        if payment_status == Purchase.PaymentStatus.FULL and amount_paid:
            if amount_paid != estimated_total:
                raise serializers.ValidationError({
                    'amount_paid': f'For FULL payment, amount_paid must equal Rs.{estimated_total}.'
                })

        # Create purchase instance
        purchase = Purchase.objects.create(**validated_data)

        # Process items - convert to proper format for create_ledger_entries
        processed_items = []
        for item in items_data:
            from product.models import Product
            product = Product.objects.get(id=item['product'])
            processed_items.append({
                'product': product,
                'quantity': item['quantity'],
                'price': item['price']
            })

        # Create ledger entries and get subtotal
        subtotal, affected_products = self.create_ledger_entries(purchase, processed_items)

        # Update purchase totals
        purchase.subtotal = subtotal
        purchase.total = subtotal - purchase.discount
        purchase.save(update_fields=['subtotal', 'total'])

        # Handle attachments from request FILES
        if request and hasattr(request, 'FILES'):
            files = request.FILES
            attachment_files = []

            # Collect all attachment files (handles both array and single file patterns)
            for key in files.keys():
                if 'attachment' in key.lower():
                    attachment_files.append(files[key])

            # Create attachment records
            for file in attachment_files:
                PurchaseAttachment.objects.create(
                    purchase=purchase,
                    file=file
                )

        if purchase.payment_status != Purchase.PaymentStatus.PENDING:
            self._create_automatic_payment(purchase, amount_paid, payment_method)

        # Recalculate product quantities
        for product in affected_products:
            Ledger.recalculate_product_quantity(product)

        # Log history
        self.log_purchase_history(
            purchase=purchase,
            user=user,
            old_items=None,
            new_items=self.serialize_items_for_history(
                list(purchase.items.values('product_id', 'product__product_name', 'quantity', 'price'))
            ),
            action="CREATED"
        )

        return purchase

    # purchase/serializers.py

    @transaction.atomic
    def update(self, instance, validated_data):
        """
        Update Purchase with 3-level control:

        1) FULL UPDATE:
        Allowed only if:
        - No payments
        - No sale consumption
        - No purchase return
        - Not fully paid

        2) HEADER UPDATE ONLY:
        If payment OR sale OR return exists (but not FULL paid)
        -> Only supplier and purchase_date allowed

        3) LOCKED:
        If payment_status == FULL
        -> No updates allowed
        """

        request = self.context.get('request')
        user = request.user if request and hasattr(request, 'user') else None

        # -------------------------------------------------
        # 🔴 1️⃣ HARD LOCK IF FULLY PAID
        # -------------------------------------------------
        if instance.payment_status == Purchase.PaymentStatus.FULL:
            raise serializers.ValidationError({
                "non_field_errors": [
                    "This purchase is fully paid and cannot be modified."
                ]
            })

        # -------------------------------------------------
        # Check business activity
        # -------------------------------------------------
        payment_exists = instance.payments.exists()

        # ✅ Correct sale detection using FIFO link
        sale_exists = Ledger.objects.filter(
            entry_type=Ledger.EntryType.SALE,
            source_purchase_ledger__purchase=instance
        ).exists()

        return_exists = Ledger.objects.filter(
            purchase=instance,
            entry_type=Ledger.EntryType.PURCHASE_RETURN
        ).exists()

        business_activity_exists = payment_exists or sale_exists or return_exists

        # -------------------------------------------------
        # 🟡 HEADER ONLY MODE
        # -------------------------------------------------
        if business_activity_exists:

            reasons = []

            if payment_exists:
                reasons.append("payments exist")

            if sale_exists:
                reasons.append("stock has been sold")

            if return_exists:
                reasons.append("purchase return exists")

            allowed_fields = {"supplier", "purchase_date", "invoice_number"}

            disallowed_fields = set(validated_data.keys()) - allowed_fields

            if disallowed_fields:
                raise serializers.ValidationError({
                    "non_field_errors": [
                        f"This purchase cannot be fully updated because {', '.join(reasons)}. "
                        f"Only supplier, purchase_date and invoice_number can be modified."
                    ]
                })

            # Apply header-only update
            for attr in allowed_fields:
                if attr in validated_data:
                    setattr(instance, attr, validated_data[attr])

            instance.save()

            return instance

        # -------------------------------------------------
        # ✅ 3️⃣ FULL UPDATE MODE (No activity)
        # -------------------------------------------------

        # Store old state for history
        old_instance = Purchase.objects.get(pk=instance.pk)
        old_items = list(
            instance.items.values(
                'product_id',
                'product__product_name',
                'quantity',
                'price'
            )
        )

        items_data = validated_data.pop("items", None)

        # Remove old ledger entries
        old_products = self.delete_ledger_entries(instance)

        # Delete old items
        instance.items.all().delete()

        # Update all other fields
        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        new_products = set()

        if items_data:
            processed_items = []

            for item in items_data:
                product = Product.objects.get(id=item["product"])
                processed_items.append({
                    "product": product,
                    "quantity": item["quantity"],
                    "price": item["price"],
                })

            subtotal, new_products = self.create_ledger_entries(
                instance,
                processed_items
            )

            instance.subtotal = subtotal
            instance.total = subtotal - instance.discount

        instance.save()

        # Recalculate product quantities
        all_affected = old_products | {p.id for p in new_products}
        for product_id in all_affected:
            try:
                product = Product.objects.get(id=product_id)
                Ledger.recalculate_product_quantity(product)
            except Product.DoesNotExist:
                pass

        # Log history
        self.log_purchase_history(
            purchase=instance,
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
# PURCHASE PAYMENT SERIALIZER
# ===================================================================
class PurchasePaymentSerializer(serializers.ModelSerializer):
    """Serializer for purchase payments (supports partial payments)"""

    purchase_total = serializers.DecimalField(
        source='purchase.total',
        max_digits=14,
        decimal_places=2,
        read_only=True
    )
    remaining_balance = serializers.SerializerMethodField()

    class Meta:
        model = PurchasePayment
        fields = [
            'id',
            'purchase',
            'purchase_total',
            'payment_date',
            'amount_paid',
            'payment_method',
            'remaining_balance',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'purchase_total', 'remaining_balance', 'created_at', 'updated_at']

    def get_remaining_balance(self, obj):
        """Calculate remaining balance after this payment"""
        total_paid = sum(p.amount_paid for p in obj.purchase.payments.all())
        return max(obj.purchase.total - total_paid, Decimal('0'))

    def validate(self, attrs):
        """Validate payment data"""
        purchase = attrs.get('purchase') or (self.instance.purchase if self.instance else None)
        amount_paid = attrs.get('amount_paid') or (self.instance.amount_paid if self.instance else None)
        payment_date = attrs.get('payment_date') or (
        self.instance.payment_date if self.instance else None
        )

        if not purchase:
            raise serializers.ValidationError({'purchase': 'Purchase is required.'})


            # ❌ Future date not allowed
        if payment_date:
            today = timezone.localdate()
            if payment_date > today:
                raise serializers.ValidationError({
                    'payment_date': 'Payment date cannot be in the future.'
                })


        # Calculate already paid (excluding current instance)
        existing_payments = purchase.payments.exclude(pk=self.instance.pk) if self.instance else purchase.payments.all()
        already_paid = sum(p.amount_paid for p in existing_payments)
        remaining = purchase.total - already_paid

        # Validate amount
        if amount_paid and amount_paid > remaining:
            raise serializers.ValidationError({
                'amount_paid': f'Payment amount (Rs.{amount_paid}) exceeds remaining balance (Rs.{remaining}).'
            })

        return attrs

    def _update_purchase_status(self, purchase):
        """Update purchase payment status based on total payments"""
        total_paid = sum(p.amount_paid for p in purchase.payments.all())

        if total_paid >= purchase.total:
            purchase.payment_status = Purchase.PaymentStatus.FULL
        elif total_paid > 0:
            purchase.payment_status = Purchase.PaymentStatus.PARTIAL
        else:
            purchase.payment_status = Purchase.PaymentStatus.PENDING

        purchase.save(update_fields=['payment_status'])

    @transaction.atomic
    def create(self, validated_data):
        """Create new payment and update purchase status"""
        payment = super().create(validated_data)
        self._update_purchase_status(payment.purchase)
        return payment

    @transaction.atomic
    def update(self, instance, validated_data):
        """Update payment and recalculate purchase status"""
        payment = super().update(instance, validated_data)
        self._update_purchase_status(payment.purchase)
        return payment


# ===================================================================
# PURCHASE DETAIL SERIALIZER (READ-ONLY)
# ===================================================================
class PurchaseDetailSerializer(serializers.ModelSerializer):
    """
    Detailed serializer for viewing complete purchase information
    Includes items, payments, and calculated fields
    """

    supplier_name = serializers.CharField(source='supplier.name', read_only=True)
    inventory_name = serializers.CharField(source='inventory.inventory_name', read_only=True)
    items = PurchaseItemSerializer(many=True, read_only=True)
    payments = PurchasePaymentSerializer(many=True, read_only=True)
    attachments = PurchaseAttachmentSerializer(many=True, read_only=True)
    total_paid = serializers.SerializerMethodField()
    remaining_amount = serializers.SerializerMethodField()

    class Meta:
        model = Purchase
        fields = [
            'id',
            'supplier', 'supplier_name',
            'inventory', 'inventory_name',
            'purchase_date',
            'payment_status',
            'attachments',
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