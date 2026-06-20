import pytest


SAMPLE_MCR_TEXT = """\
Purchase Order No. PO-2024-001
Vendor Number: V-12345
Date: 15.01.2024
Payment Terms: Net 30
VAT Registration No.: SE123456789

LINE ITEMS:
ART10247 Widget Alpha 1 Pieces 5,00 5,00
ART20001 Widget Beta 10 Pieces 0,50 5,00
Total EUR 10,00
"""


@pytest.fixture
def sample_mcr_text():
    return SAMPLE_MCR_TEXT
