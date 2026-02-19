from decimal import Decimal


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

