# ===================================================================
# UPDATE TIER MIXIN
# ===================================================================
# Drop this file anywhere (e.g. utils/update_tier.py) and import it
# in both purchase/serializers.py and sales/serializers.py.
#
# Each tier exposes:
#   tier         : str   – "LOCKED" | "HEADER_ONLY" | "FULL"
#   allowed_fields: list  – fields the frontend should enable
#   reasons      : list  – human-readable explanation (for tooltips)
# ===================================================================

from inventory.models import Ledger


class PurchaseUpdateTierMixin:
    """
    Mixin for PurchaseSerializer.
    Adds a read-only `update_tier` field to every response.
    """

    def get_update_tier(self, obj):
        """
        Determine the current update tier of a Purchase.

        Tier 3 – LOCKED
            payment_status == FULL
            → No field can be changed.

        Tier 2 – HEADER_ONLY
            Any of:
              • payments exist
              • stock from this purchase has been sold  (SALE ledger entries)
              • a purchase return exists
            → Only: supplier, purchase_date, invoice_number

        Tier 1 – FULL
            None of the above.
            → All fields editable.
        """

        # ── Tier 3: Fully paid ──────────────────────────────────────
        if obj.payment_status == obj.PaymentStatus.FULL:
            return {
                "tier": "LOCKED",
                "allowed_fields": [],
                "reasons": ["This purchase is fully paid and cannot be modified."],
            }

        reasons = []

        # ── Check business activity ─────────────────────────────────
        payment_exists = obj.payments.exists()

        sale_exists = Ledger.objects.filter(
            entry_type=Ledger.EntryType.SALE,
            source_purchase_ledger__purchase=obj,
        ).exists()

        return_exists = Ledger.objects.filter(
            purchase=obj,
            entry_type=Ledger.EntryType.PURCHASE_RETURN,
        ).exists()

        if payment_exists:
            reasons.append("payments exist")
        if sale_exists:
            reasons.append("stock has been sold")
        if return_exists:
            reasons.append("purchase return exists")

        # ── Tier 2: Header-only ─────────────────────────────────────
        if reasons:
            # supplier is locked once stock has been sold
            allowed_fields = ["purchase_date", "invoice_number"]
            if not sale_exists:
                allowed_fields.insert(0, "supplier")
            return {
                "tier": "HEADER_ONLY",
                "allowed_fields": allowed_fields,
                "reasons": reasons,
            }

        # ── Tier 1: Full update ─────────────────────────────────────
        return {
            "tier": "FULL",
            "allowed_fields": [
                "supplier", "inventory", "purchase_date",
                "payment_status", "discount", "invoice_number", "items",
            ],
            "reasons": [],
        }


class SaleUpdateTierMixin:
    """
    Mixin for SaleSerializer.
    Adds a read-only `update_tier` field to every response.
    """

    def get_update_tier(self, obj):
        """
        Determine the current update tier of a Sale.

        Tier 3 – LOCKED
            payment_status == FULL
            → No field can be changed.

        Tier 2 – HEADER_ONLY
            Any of:
              • payments exist
              • a sale return exists
            → Only: customer, sale_date, invoice_number

        Tier 1 – FULL
            None of the above.
            → All fields editable.
        """

        # ── Tier 3: Fully paid ──────────────────────────────────────
        if obj.payment_status == obj.PaymentStatus.FULL:
            return {
                "tier": "LOCKED",
                "allowed_fields": [],
                "reasons": ["This sale is fully paid and cannot be modified."],
            }

        reasons = []

        # ── Check business activity ─────────────────────────────────
        payment_exists = obj.payments.exists()

        return_exists = Ledger.objects.filter(
            entry_type=Ledger.EntryType.SALE_RETURN,
            sale=obj,
        ).exists()

        if payment_exists:
            reasons.append("payments exist")
        if return_exists:
            reasons.append("sale return exists")

        # ── Tier 2: Header-only ─────────────────────────────────────
        if reasons:
            return {
                "tier": "HEADER_ONLY",
                "allowed_fields": ["customer", "sale_date", "invoice_number"],
                "reasons": reasons,
            }

        # ── Tier 1: Full update ─────────────────────────────────────
        return {
            "tier": "FULL",
            "allowed_fields": [
                "customer", "inventory", "sale_date",
                "payment_status", "discount", "items",
            ],
            "reasons": [],
        }