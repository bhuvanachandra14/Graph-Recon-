import pandas as pd
import random
import uuid
from datetime import datetime, timedelta

# Configuration
NUM_VENDORS = 50
NUM_BUYERS = 20
INVOICES_PER_RELATION = 5
YOUR_COMPANY_GSTIN = "07BBBBB1234B1Z5"

# 1. Generate Realistic GSTINs
def generate_gstin(state_code):
    chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    pan = "".join(random.choices("ABCDEFGHIJKLMNOPQRSTUVWXYZ", k=5)) + \
          "".join(random.choices("0123456789", k=4)) + \
          random.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    return f"{state_code}{pan}1Z{random.choice(chars)}"

vendors = [{"gstin": generate_gstin("07"), "name": f"Vendor {i} Ltd"} for i in range(NUM_VENDORS)]
buyers = [{"gstin": generate_gstin("07"), "name": f"Buyer {i} Corp"} for i in range(NUM_BUYERS)]

gstr1_rows = []
gstr2b_rows = []

# --- GENERATE GSTR-1 (Your Outward Sales to Buyers) ---
for buyer in buyers:
    for _ in range(INVOICES_PER_RELATION):
        inv_date = datetime(2023, random.randint(1, 12), random.randint(1, 28)).strftime('%d-%b-%Y')
        taxable_value = round(random.uniform(5000, 50000), 2)
        tax = round(taxable_value * 0.18, 2)
        invoice_id = f"SALE-{random.randint(10000, 99999)}"
        
        # Valid Sale (matches perfectly in reality, but since engine only checks YOUR files:
        # We just populate GSTR1 to show you sold things.)
        gstr1_rows.append({
            "GSTIN/UIN of Recipient": buyer["gstin"],
            "Receiver Name": buyer["name"],
            "Invoice Number": invoice_id,
            "Invoice date": inv_date,
            "Invoice Value": taxable_value + tax,
            "Rate": 18,
            "Taxable Value": taxable_value,
            "Integrated Tax": tax,
            "Central Tax": 0,
            "State/UT Tax": 0
        })

# --- GENERATE GSTR-2B (Your Inward Purchases from Vendors) ---
for vendor in vendors:
    for _ in range(INVOICES_PER_RELATION):
        inv_date = datetime(2023, random.randint(1, 12), random.randint(1, 28)).strftime('%d-%b-%Y')
        taxable_value = round(random.uniform(1000, 20000), 2)
        tax = round(taxable_value * 0.18, 2)
        invoice_id = f"PUR-{random.randint(10000, 99999)}"

        gstr2b_rows.append({
            "GSTIN of Supplier": vendor["gstin"],
            "Trade/Legal Name": vendor["name"],
            "Invoice number": invoice_id,
            "Invoice Date": inv_date,
            "Invoice Value": taxable_value + tax,
            "Rate(%)": 18.0,
            "Taxable Value": taxable_value,
            "Integrated Tax": tax,
            "Central Tax": 0,
            "State/UT Tax": 0,
            "ITC Availability": "Y"
        })

# --- INJECT INTENTIONAL ANOMALIES FOR THE KNOWLEDGE GRAPH ---

# Anomaly 1: High Risk Ghost Vendors (Shell companies claiming they sold you millions, but they don't exist)
for _ in range(5):
    ghost_gstin = generate_gstin("09")
    fake_tax = round(random.uniform(50000, 200000), 2)
    fake_val = round(fake_tax / 0.18, 2)
    gstr2b_rows.append({
        "GSTIN of Supplier": ghost_gstin,
        "Trade/Legal Name": "GHOST SHELL CORP",
        "Invoice number": f"FAKE-{random.randint(100, 999)}",
        "Invoice Date": "15-Dec-2023",
        "Invoice Value": fake_val + fake_tax,
        "Rate(%)": 18.0,
        "Taxable Value": fake_val,
        "Integrated Tax": fake_tax, # Massive tax claim
        "Central Tax": 0,
        "State/UT Tax": 0,
        "ITC Availability": "Y"
    })

# Anomaly 2: Value Mismatches (Vendors who underreported their tax to the govt)
# To simulate this, we just need the same invoice on both sides but with different math.
# Since we only ingest GSTR1 vs 2B for the *central node*, if a vendor underreported,
# their GSTR-1 wouldn't match our GSTR-2B.
# (Note: In our current architecture, GSTR1 = Your Sales. GSTR2B = Your Purchases. 
#  To show a value mismatch on your purchases, we'd need the vendor's GSTR1. 
#  Since we don't have it, we'll intentionally corrupt some of YOUR outward sales (claim buyer owes you more than they filed).)

# Corrupt 3 random records in GSTR1
for _ in range(3):
    idx = random.randint(0, len(gstr1_rows)-1)
    corrupted_row = gstr1_rows[idx].copy()
    corrupted_row["GSTIN/UIN of Recipient"] = YOUR_COMPANY_GSTIN # Swap the direction to trick the engine
    corrupted_row["Integrated Tax"] = corrupted_row["Integrated Tax"] - 500 # You declared 500 less than the buyer claims
    
    # Put it in GSTR2B as the buyer claiming massive ITC from you
    gstr2b_rows.append({
        "GSTIN of Supplier": YOUR_COMPANY_GSTIN,
        "Trade/Legal Name": "You",
        "Invoice number": corrupted_row["Invoice Number"],
        "Invoice Date": corrupted_row["Invoice date"],
        "Invoice Value": corrupted_row["Invoice Value"] + 590, # Buyer claims more
        "Rate(%)": 18.0,
        "Taxable Value": corrupted_row["Taxable Value"],
        "Integrated Tax": corrupted_row["Integrated Tax"] + 500, # Buyer claims 500 more tax
        "Central Tax": 0,
        "State/UT Tax": 0,
        "ITC Availability": "Y"
    })

# Save to CSV
df_gstr1 = pd.DataFrame(gstr1_rows)
df_gstr2b = pd.DataFrame(gstr2b_rows)

df_gstr1.to_csv("kaggle_massive_gstr1.csv", index=False)
df_gstr2b.to_csv("kaggle_massive_gstr2b.csv", index=False)

print(f"✅ Generated {len(df_gstr1)} Sales Records in kaggle_massive_gstr1.csv")
print(f"✅ Generated {len(df_gstr2b)} Purchase Records in kaggle_massive_gstr2b.csv")
print("🔥 Injected 5 Ghost ITC Anomalies and 3 Value Mismatches for the Graph to find.")
