from decimal import Decimal
from django.db.models import Sum
from inventory.models import Ledger
from sales.models import Sale


def get_net_profit(start_date, end_date):
    from adjustments.models import SaleReturn
    from expense.models import Expense

    # Revenue from sales in the period
    revenue = Sale.objects.filter(
        sale_date__gte=start_date,
        sale_date__lte=end_date
    ).aggregate(total=Sum('total'))['total'] or Decimal('0')

    # Deduct approved sale returns — filter by the original sale's date
    # (consistent with how todaysSales/yesterdaysSales KPIs work)
    sale_returns = SaleReturn.objects.filter(
        status='APPROVED',
        original_sale__sale_date__gte=start_date,
        original_sale__sale_date__lte=end_date,
    ).aggregate(total=Sum('total'))['total'] or Decimal('0')

    net_revenue = revenue - sale_returns

    # COGS: only actual sale consumption entries
    # sale__sale_date filter implicitly excludes purchase returns (they have sale_id=None)
    # DO NOT subtract sale return entries — their unit_price is selling price not cost
    overall_cogs_of_sale = Ledger.objects.filter(
        entry_type=Ledger.EntryType.SALE,
        sale__sale_date__gte=start_date,
        sale__sale_date__lte=end_date,
    ).aggregate(total=Sum('total_price'))['total'] or Decimal('0')

    overall_cogs_of_sale_return = Ledger.objects.filter(
        entry_type=Ledger.EntryType.SALE_RETURN,
        sale__sale_date__gte=start_date,
        sale__sale_date__lte=end_date,
    ).aggregate(total=Sum('total_price'))['total'] or Decimal('0')

    cogs = overall_cogs_of_sale - overall_cogs_of_sale_return

    # Operating expenses in the period
    operating_expenses = Expense.objects.filter(
        expense_date__gte=start_date,
        expense_date__lte=end_date,
    ).aggregate(total=Sum('amount'))['total'] or Decimal('0')

    # Gross Profit − Operating Expenses = Net Profit
    return net_revenue - cogs - operating_expenses