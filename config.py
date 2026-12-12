"""
Central configuration for Roddy's Coffee POS.

Every other file imports DATABASE_PATH from here instead of hardcoding
"roddy_cafe.db". That one change fixes the most common Streamlit bug:
if you ever launch `streamlit run` from a different folder, a relative
path silently creates a *second, empty* database next to it and your
orders seem to disappear. This path always points at the folder this
file lives in, no matter where you run python from.
"""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = str(BASE_DIR / "roddy_cafe.db")
LOG_PATH = str(BASE_DIR / "pos_errors.log")
LOGO_PATH = BASE_DIR / "monthly_sales" / "e-bill" / "roddy_logo.png"

SHOP_NAME = "RODDY'S COFFEE"
RECEIPT_NAME = "RODDY'S COFFEE"
SHOP_ADDRESS_LINES = [
	"Marol, Andheri (East)",
	"Mumbai 400093, Maharashtra",
]
GSTIN = "27ABCDE1234F1Z5"

# Used only if the `settings` table is ever empty — normal operation
# always reads the live rates out of the database, not these.
DEFAULT_CGST_RATE = 2.5
DEFAULT_SGST_RATE = 2.5

INVOICE_PREFIX = "RC"