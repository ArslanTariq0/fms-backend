from django.shortcuts import render
from django.http import HttpResponse
from django.template.loader import render_to_string
from django.views import View
from django.shortcuts import get_object_or_404
from django.utils import timezone
from decimal import Decimal
import base64
import math
import os


# ---------------------------------------------------------------------------
# Helper: convert number to English words
# ---------------------------------------------------------------------------
def _int_to_words(n: int) -> str:
    """Convert an integer to English words (handles up to millions)."""
    if n == 0:
        return "Zero"

    ones = [
        "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight",
        "Nine", "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen",
        "Sixteen", "Seventeen", "Eighteen", "Nineteen",
    ]
    tens = [
        "", "", "Twenty", "Thirty", "Forty", "Fifty",
        "Sixty", "Seventy", "Eighty", "Ninety",
    ]

    def _below_thousand(num):
        if num == 0:
            return ""
        elif num < 20:
            return ones[num]
        elif num < 100:
            return tens[num // 10] + (" " + ones[num % 10] if num % 10 else "")
        else:
            rest = _below_thousand(num % 100)
            return ones[num // 100] + " Hundred" + (" " + rest if rest else "")

    result = ""
    if n >= 1_000_000:
        result += _below_thousand(n // 1_000_000) + " Million "
        n %= 1_000_000
    if n >= 1_000:
        result += _below_thousand(n // 1_000) + " Thousand "
        n %= 1_000
    result += _below_thousand(n)
    return result.strip()


def amount_to_words(amount: Decimal) -> str:
    """Convert a Decimal PKR amount to words, e.g. 'Twenty-Seven Thousand Seven Hundred Forty Only'"""
    total = int(amount)
    paise = round((amount - total) * 100)

    words = _int_to_words(total)
    result = f"{words} Rupees"
    if paise:
        result += f" and {_int_to_words(int(paise))} Paisa"
    result += " Only"
    return result


# ---------------------------------------------------------------------------
# Invoice View
# ---------------------------------------------------------------------------
class SaleInvoiceView(View):
    """
    GET /api/sales/<pk>/invoice/
    Returns a PDF invoice for the given sale.

    Query params:
        format=html   → returns raw HTML (useful for debugging)
    """

    def get(self, request, pk, *args, **kwargs):
        from sales.models import Sale  # local import to avoid circular

        sale = get_object_or_404(
            Sale.objects.select_related("customer", "inventory")
            .prefetch_related("items__product", "payments"),
            pk=pk,
        )

        # ── Calculated fields ──────────────────────────────────────────────
        total_paid = sum(p.amount_paid for p in sale.payments.all())
        remaining_amount = max(sale.total - total_paid, Decimal("0"))

        # Attach line_total to each item (used in template)
        for item in sale.items.all():
            item.line_total = item.quantity * item.price

        # ── Logo as base64 (so WeasyPrint doesn't need to fetch it over HTTP) ──
        from django.conf import settings
        logo_data_uri = ""
        for static_dir in [
            *getattr(settings, "STATICFILES_DIRS", []),
            getattr(settings, "STATIC_ROOT", ""),
        ]:
            logo_path = os.path.join(str(static_dir), "images", "aj_logo.png")
            if os.path.exists(logo_path):
                with open(logo_path, "rb") as f:
                    logo_data_uri = "data:image/png;base64," + base64.b64encode(f.read()).decode()
                break

        # ── Context ────────────────────────────────────────────────────────
        context = {
            "sale": sale,
            "total_paid": total_paid,
            "remaining_amount": remaining_amount,
            "amount_in_words": amount_to_words(sale.total),
            "generated_date": timezone.localdate().strftime("%d %b %Y"),
            "company_name": "AjGroupp",   # ← change or pull from settings
            "logo_data_uri": logo_data_uri,
        }

        # ── Render HTML ────────────────────────────────────────────────────
        html_string = render_to_string("sales/sale_invoice.html", context, request=request)

        # Debug mode: return HTML directly
        if request.GET.get("format") == "html":
            return HttpResponse(html_string, content_type="text/html")

        # ── Generate PDF ───────────────────────────────────────────────────
        try:
            from weasyprint import HTML, CSS
            from weasyprint.text.fonts import FontConfiguration

            font_config = FontConfiguration()
            pdf_file = HTML(string=html_string, base_url=request.build_absolute_uri("/")).write_pdf(
                font_config=font_config
            )
        except ImportError:
            return HttpResponse(
                "WeasyPrint is not installed. Run: pip install weasyprint",
                status=500,
                content_type="text/plain",
            )
        except Exception as exc:
            return HttpResponse(
                f"PDF generation failed: {exc}",
                status=500,
                content_type="text/plain",
            )

        filename = f"invoice_sale_{sale.id}_{sale.sale_date}.pdf"
        response = HttpResponse(pdf_file, content_type="application/pdf")
        # 'inline' → opens in browser tab; change to 'attachment' to force download
        response["Content-Disposition"] = f'inline; filename="{filename}"'
        return response