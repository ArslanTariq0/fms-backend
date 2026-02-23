from decimal import Decimal
from django.db.models import Sum
from inventory.models import Ledger
from sales.models import Sale


def get_net_profit(start_date, end_date):
    from adjustments.models import SaleReturn  # adjust import path as needed

    # Revenue from sales in the period
    revenue = Sale.objects.filter(
        sale_date__gte=start_date,
        sale_date__lte=end_date
    ).aggregate(total=Sum('total'))['total'] or Decimal('0')

    # Deduct approved sale returns — credit notes reduce revenue
    sale_returns = SaleReturn.objects.filter(
        status='APPROVED',
        return_date__gte=start_date,
        return_date__lte=end_date
    ).aggregate(total=Sum('total'))['total'] or Decimal('0')

    net_revenue = revenue - sale_returns

    # COGS: only actual sale consumption entries
    # quantity < 0 ensures it's a deduction entry
    # sale__sale_date filter implicitly excludes purchase returns (they have sale_id=None)
    # DO NOT subtract sale return entries — their unit_price is selling price not cost
    cogs = Ledger.objects.filter(
        quantity__lt=0,
        sale__sale_date__gte=start_date,
        sale__sale_date__lte=end_date
    ).aggregate(total=Sum('total_price'))['total'] or Decimal('0')

    overall_cogs_whose_sale_not_return = Ledger.objects.filter(
        quantity__lt=0,
        sale__sale_date__gte=start_date,
        sale__sale_date__lte=end_date,
        sale_id__isnull=False
    ).aggregate(total=Sum('total_price'))['total'] or Decimal('0')

    overall_cogs_whose_sale_return = Ledger.objects.filter(
        quantity__gt=0,
        sale__sale_date__gte=start_date,
        sale__sale_date__lte=end_date,
        sale_id__isnull=False,
        source_purchase_ledger__isnull=True
    ).aggregate(total=Sum('total_price'))['total'] or Decimal('0')

    cogs = overall_cogs_whose_sale_not_return - overall_cogs_whose_sale_return

    return net_revenue - cogs