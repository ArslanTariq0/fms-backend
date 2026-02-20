from decimal import Decimal

from django.db.models import Sum

from inventory.models import Ledger
from sales.models import Sale


def get_net_profit(start_date, end_date):
    revenue = Sale.objects.filter(
        sale_date__gte=start_date,
        sale_date__lte=end_date
    ).aggregate(total=Sum('total'))['total'] or Decimal('0')

    cogs = Ledger.objects.filter(
        quantity__lt=0,  # sale entries only
        sale__sale_date__gte=start_date,
        sale__sale_date__lte=end_date
    ).aggregate(total=Sum('total_price'))['total'] or Decimal('0')

    return revenue - cogs