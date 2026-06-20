import pytest


# Reflects the actual pdfplumber text extraction output from the MCR purchase order PDF.
# The PDF layout collapses column headers and values into a mixed linear stream.
SAMPLE_MCR_TEXT = """\
Purchase Order
100000
No.
L00141
Vendor No. Page
1
Order Date 24-08-16
Payment Terms 30 dagar netto
Note of Goods MCR03
Buy-from Contact Karin Schaefer
VAT Registration No. DE814860766

ART10247 Vändskiva (komplett) 1 Pieces 5,00 5,00

EUR 5,00
Amount Excl. VAT
"""


@pytest.fixture
def sample_mcr_text():
    return SAMPLE_MCR_TEXT
