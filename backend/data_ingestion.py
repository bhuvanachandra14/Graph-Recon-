import pandas as pd
from typing import List, Dict

def parse_gstr1_csv(filepath: str, supplier_gstin: str) -> List[Dict]:
    """
    Parses a standard GSTR-1 B2B CSV file.
    Expected columns:
    - GSTIN/UIN of Recipient
    - Receiver Name
    - Invoice Number
    - Invoice date
    - Invoice Value
    - Rate
    - Taxable Value
    - Integrated Tax
    - Central Tax
    - State/UT Tax
    """
    df = pd.read_csv(filepath)
    # Basic cleanup
    df.columns = df.columns.str.strip()
    
    invoices = []
    # Using iterrows for simplicity; for huge files, vectorization is preferred.
    for _, row in df.iterrows():
        try:
            buyer_gstin = str(row.get('GSTIN/UIN of Recipient', '')).strip()
            invoice_num = str(row.get('Invoice Number', '')).strip()
            
            if not buyer_gstin or pd.isna(buyer_gstin) or not invoice_num or pd.isna(invoice_num):
                continue

            inv_value = float(row.get('Invoice Value', 0)) if not pd.isna(row.get('Invoice Value')) else 0.0
            tax_val = float(row.get('Taxable Value', 0)) if not pd.isna(row.get('Taxable Value')) else 0.0
            igst = float(row.get('Integrated Tax', 0)) if not pd.isna(row.get('Integrated Tax')) else 0.0
            cgst = float(row.get('Central Tax', 0)) if not pd.isna(row.get('Central Tax')) else 0.0
            sgst = float(row.get('State/UT Tax', 0)) if not pd.isna(row.get('State/UT Tax')) else 0.0
            total_tax = igst + cgst + sgst

            invoices.append({
                "type": "GSTR-1",
                "supplier_gstin": supplier_gstin,
                "buyer_gstin": buyer_gstin,
                "invoice_id": invoice_num,
                "invoice_date": str(row.get('Invoice date', '')),
                "total_value": inv_value,
                "taxable_value": tax_val,
                "total_tax": total_tax
            })
        except Exception as e:
            # Skip rows with parsing errors
            continue

    return invoices

def parse_gstr2b_csv(filepath: str, buyer_gstin: str) -> List[Dict]:
    """
    Parses a standard GSTR-2B B2B CSV file.
    Expected columns:
    - GSTIN of Supplier
    - Invoice number
    - Invoice Date
    - Invoice Value
    - Rate(%)
    - Taxable Value
    - Integrated Tax
    - Central Tax
    - State/UT Tax
    - ITC Availability
    """
    df = pd.read_csv(filepath)
    df.columns = df.columns.str.strip()
    
    invoices = []
    for _, row in df.iterrows():
        try:
            supplier_gst = str(row.get('GSTIN of Supplier', '')).strip()
            invoice_num = str(row.get('Invoice number', '')).strip()
            
            if not supplier_gst or pd.isna(supplier_gst) or not invoice_num or pd.isna(invoice_num):
                continue
            
            inv_value = float(row.get('Invoice Value', 0)) if not pd.isna(row.get('Invoice Value')) else 0.0
            tax_val = float(row.get('Taxable Value', 0)) if not pd.isna(row.get('Taxable Value')) else 0.0
            igst = float(row.get('Integrated Tax', 0)) if not pd.isna(row.get('Integrated Tax')) else 0.0
            cgst = float(row.get('Central Tax', 0)) if not pd.isna(row.get('Central Tax')) else 0.0
            sgst = float(row.get('State/UT Tax', 0)) if not pd.isna(row.get('State/UT Tax')) else 0.0
            total_tax = igst + cgst + sgst

            itc_available = str(row.get('ITC Availability', 'Y')).strip().upper() == 'Y'

            invoices.append({
                "type": "GSTR-2B",
                "supplier_gstin": supplier_gst,
                "buyer_gstin": buyer_gstin,
                "invoice_id": invoice_num,
                "invoice_date": str(row.get('Invoice Date', '')),
                "total_value": inv_value,
                "taxable_value": tax_val,
                "total_tax": total_tax,
                "itc_available": itc_available
            })
        except Exception as e:
            continue

    return invoices
