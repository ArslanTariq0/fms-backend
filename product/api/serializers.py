# core/api/serializers.py
from rest_framework import serializers
from product.models import Product  # Adjust path if needed
from inventory.models import Ledger,Inventory
from django.db.models import Sum


class ProductSerializer(serializers.ModelSerializer):

    class Meta:
        model = Product
        fields = "__all__"


class ProductInfoSerializer(serializers.ModelSerializer):
    inventories = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            'id',
            'product_name',
            'product_category',
            'unit_of_measure',
            'inventories'
        ]

    def get_inventories(self, obj):
        request = self.context.get('request')
        inventory_id = request.query_params.get('inventory') if request else None
        supplier_id = request.query_params.get('supplier') if request else None

        ledger_qs = Ledger.objects.filter(product=obj,sale__id__isnull=True)

        if inventory_id:
            ledger_qs = ledger_qs.filter(inventory_id=inventory_id)

        if supplier_id:
            ledger_qs = ledger_qs.filter(purchase__supplier_id=supplier_id)

        ledger_data = (
            ledger_qs
            .values('inventory__id', 'inventory__inventory_name')
            .annotate(total_quantity=Sum('remaining_quantity'))
        )

        return [
            {
                'inventory_id': entry['inventory__id'],
                'inventory_name': entry['inventory__inventory_name'],
                'quantity': entry['total_quantity'] or 0
            }
            for entry in ledger_data
        ]


class ProductDetailSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source='product_name', read_only=True)
    category = serializers.CharField(source='product_category', read_only=True)
    unit = serializers.CharField(source='unit_of_measure', read_only=True)
    price = serializers.SerializerMethodField()
    stats = serializers.SerializerMethodField()
    stock_by_inventory = serializers.SerializerMethodField()
    purchases = serializers.SerializerMethodField()
    sales = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            'id', 'name', 'sku', 'category', 'unit', 'price', 'is_active', 'created_at',
            'stats', 'stock_by_inventory', 'purchases', 'sales',
        ]

    def get_price(self, obj):
        from purchase.models import PurchaseItem
        from django.db.models import Avg
        avg = PurchaseItem.objects.filter(product=obj).aggregate(avg=Avg('price'))['avg']
        return round(avg, 2) if avg is not None else None

    def get_stats(self, obj):
        from purchase.models import PurchaseItem
        from sales.models import SaleItem
        from adjustments.models import PurchaseReturnItem, SaleReturnItem
        from django.db.models import Sum, F, ExpressionWrapper, DecimalField

        dec_field = DecimalField(max_digits=14, decimal_places=2)
        line_total = ExpressionWrapper(F('quantity') * F('price'), output_field=dec_field)

        # ── Gross purchases ───────────────────────────────────────
        purchase_agg = PurchaseItem.objects.filter(product=obj).aggregate(
            total_qty=Sum('quantity'),
            total_cost=Sum(line_total),
        )
        gross_purchased_qty = purchase_agg['total_qty'] or 0
        gross_cost = purchase_agg['total_cost'] or 0

        # ── Purchase returns (APPROVED only) ──────────────────────
        pr_agg = PurchaseReturnItem.objects.filter(
            product=obj,
            purchase_return__status='APPROVED',
        ).aggregate(
            total_qty=Sum('quantity'),
            total_cost=Sum(line_total),
        )
        returned_purchased_qty = pr_agg['total_qty'] or 0
        returned_cost = pr_agg['total_cost'] or 0

        # ── Net purchase figures ───────────────────────────────────
        total_purchased_qty = gross_purchased_qty - returned_purchased_qty
        total_cost = gross_cost - returned_cost
        avg_purchase_price = (total_cost / total_purchased_qty) if total_purchased_qty else 0

        # ── Gross sales ───────────────────────────────────────────
        sale_agg = SaleItem.objects.filter(product=obj).aggregate(
            total_qty=Sum('quantity'),
            total_revenue=Sum(line_total),
        )
        gross_sold_qty = sale_agg['total_qty'] or 0
        gross_revenue = sale_agg['total_revenue'] or 0

        # ── Sale returns (APPROVED only) ──────────────────────────
        sr_agg = SaleReturnItem.objects.filter(
            product=obj,
            sale_return__status='APPROVED',
        ).aggregate(
            total_qty=Sum('quantity'),
            total_revenue=Sum(line_total),
        )
        returned_sold_qty = sr_agg['total_qty'] or 0
        returned_revenue = sr_agg['total_revenue'] or 0

        # ── Net sale figures ──────────────────────────────────────
        total_sold_qty = gross_sold_qty - returned_sold_qty
        total_revenue = gross_revenue - returned_revenue
        avg_sale_price = (total_revenue / total_sold_qty) if total_sold_qty else 0

        gross_profit = total_revenue - total_cost

        return {
            'total_purchased_qty': total_purchased_qty,
            'total_sold_qty': total_sold_qty,
            'current_stock': obj.quantity,
            'avg_purchase_price': round(avg_purchase_price, 2),
            'avg_sale_price': round(avg_sale_price, 2),
            'total_revenue': round(total_revenue, 2),
            'total_cost': round(total_cost, 2),
            'gross_profit': round(gross_profit, 2),
        }

    def get_stock_by_inventory(self, obj):
        ledger_qs = (
            Ledger.objects
            .filter(
                product=obj,
                entry_type__in=[
                    Ledger.EntryType.PURCHASE,
                    Ledger.EntryType.ADJ_INCREASE,
                    Ledger.EntryType.SALE_RETURN,
                ],
            )
            .values('inventory__id', 'inventory__inventory_name')
            .annotate(current_stock=Sum('remaining_quantity'))
        )

        return [
            {
                'inventory_id': entry['inventory__id'],
                'inventory_name': entry['inventory__inventory_name'],
                'current_stock': entry['current_stock'] or 0,
            }
            for entry in ledger_qs
        ]

    def get_purchases(self, obj):
        from purchase.models import PurchaseItem
        items = (
            PurchaseItem.objects
            .filter(product=obj)
            .select_related('purchase', 'purchase__supplier')
            .order_by('-purchase__purchase_date', '-purchase__id')
        )

        result = []
        for item in items:
            purchase = item.purchase
            price = item.price
            result.append({
                'purchase_id': purchase.id,
                'purchase_date': purchase.purchase_date,
                'supplier_name': purchase.supplier.name,
                'quantity': item.quantity,
                'price_per_unit': round(price, 2) if price is not None else None,
                'total_amount': round(item.quantity * price, 2) if price is not None else None,
                'expiry_date': item.expiry_date,
                'payment_status': purchase.payment_status,
            })
        return result

    def get_sales(self, obj):
        from sales.models import SaleItem
        items = (
            SaleItem.objects
            .filter(product=obj)
            .select_related('sale', 'sale__customer')
            .order_by('-sale__sale_date', '-sale__id')
        )

        result = []
        for item in items:
            sale = item.sale
            price = item.price
            sale_type = 'cash' if sale.payment_status == 'FULL' else 'credit'
            result.append({
                'sale_id': sale.id,
                'sale_code': f'SL-{sale.id:03d}',
                'sale_date': sale.sale_date,
                'customer_name': sale.customer.name if sale.customer_id else None,
                'quantity': item.quantity,
                'price_per_unit': round(price, 2) if price is not None else None,
                'total_amount': round(item.quantity * price, 2) if price is not None else None,
                'sale_type': sale_type,
            })
        return result
