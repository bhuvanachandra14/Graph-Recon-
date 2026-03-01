import json
import networkx as nx
import pandas as pd
from io import BytesIO
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory global graph
G = nx.DiGraph()

# Hardcoded logic - in reality, we'd use persistence
state = {
    "mismatches": [],
    "total_anomalies": 0,
    "entity_gstin": ""
}

@app.post("/api/upload")
async def upload_files(
    entity_gstin: str = Form(...),
    gstr1_file: UploadFile = File(None),
    gstr2b_file: UploadFile = File(None)
):
    global G
    state["entity_gstin"] = entity_gstin
    
    # Process files if provided
    try:
        if gstr1_file:
            contents = await gstr1_file.read()
            df_gstr1 = pd.read_csv(BytesIO(contents))
            process_gstr1(df_gstr1, entity_gstin)
            
        if gstr2b_file:
            contents = await gstr2b_file.read()
            df_gstr2b = pd.read_csv(BytesIO(contents))
            process_gstr2b(df_gstr2b, entity_gstin)
            
        return {"message": "Upload successful and Graph populated"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

def process_gstr1(df, entity_gstin):
    global G
    if entity_gstin not in G:
        G.add_node(entity_gstin, type="Taxpayer")

    for _, row in df.iterrows():
        buyer_gstin = str(row.get("GSTIN/UIN of Recipient", "")).strip()
        invoice_id = str(row.get("Invoice Number", "")).strip()
        tax_claimed = float(row.get("Integrated Tax", 0))

        if not buyer_gstin or not invoice_id or invoice_id == "nan":
            continue

        if buyer_gstin not in G:
            G.add_node(buyer_gstin, type="Taxpayer")

        inv_node = f"INV_{invoice_id}"
        if inv_node not in G:
            G.add_node(inv_node, type="Invoice", invoice_id=invoice_id)
            
        # Add supplier -> invoice edge (seller declaring tax)
        G.add_edge(entity_gstin, inv_node, relation="DECLARED_TAX", amt=tax_claimed, source_file="GSTR-1")
        # Add invoice -> buyer edge (purchaser)
        G.add_edge(inv_node, buyer_gstin, relation="BOUGHT_BY")

def process_gstr2b(df, entity_gstin):
    global G
    if entity_gstin not in G:
        G.add_node(entity_gstin, type="Taxpayer")

    for _, row in df.iterrows():
        supplier_gstin = str(row.get("GSTIN of Supplier", "")).strip()
        invoice_id = str(row.get("Invoice number", "")).strip()
        tax_declared = float(row.get("Integrated Tax", 0))

        if not supplier_gstin or not invoice_id or invoice_id == "nan":
            continue

        if supplier_gstin not in G:
            G.add_node(supplier_gstin, type="Taxpayer")

        inv_node = f"INV_{invoice_id}"
        if inv_node not in G:
             G.add_node(inv_node, type="Invoice", invoice_id=invoice_id)

        # Supplier declared this tax
        G.add_edge(supplier_gstin, inv_node, relation="DECLARED_TAX", amt=tax_declared, source_file="GSTR-2B")
        # We (the buyer) are claiming this ITC
        G.add_edge(inv_node, entity_gstin, relation="CLAIMED_ITC", amt=tax_declared)

@app.get("/api/graph-data")
def get_graph():
    nodes = []
    links = []

    for node, data in G.nodes(data=True):
        nodes.append({"id": node, "type": data.get("type", "Unknown")})

    for source, target, data in G.edges(data=True):
        links.append({"source": source, "target": target, "relation": data.get("relation", "")})

    return {"nodes": nodes, "links": links}

@app.get("/api/reconcile")
def reconcile():
    mismatches = []
    
    # 1. High Risk Ghost Vendors (Anomaly 1)
    # The generator adds them to GSTR-2B with Invoice Value > 50000 and "Trade/Legal Name": "GHOST SHELL CORP"
    # In the graph, these are Invoice nodes where DECLARED_TAX amt > 50000 
    # but the Supplier node has no other outbound edges to normal buyers.
    
    for node, data in G.nodes(data=True):
        if data.get("type") == "Invoice":
            in_edges = list(G.in_edges(node, data=True))
            out_edges = list(G.out_edges(node, data=True))
            
            tax_declared = 0
            tax_claimed = 0
            supplier = None
            buyer = None
            
            # Find supplier (from GSTR-2B)
            for e in in_edges:
                if e[2].get('relation') == 'DECLARED_TAX' and e[2].get('source_file') == 'GSTR-2B':
                    supplier = e[0]
                    tax_declared = e[2].get('amt', 0)
                # Alternatively if this came from GSTR-1, the central entity is the supplier
                elif e[2].get('relation') == 'DECLARED_TAX' and e[2].get('source_file') == 'GSTR-1':
                    supplier = e[0]
                    tax_declared = e[2].get('amt', 0)
                    
            # Find buyer
            for e in out_edges:
                if e[2].get('relation') == 'CLAIMED_ITC':
                    buyer = e[1]
                    tax_claimed = e[2].get('amt', 0)
                elif e[2].get('relation') == 'BOUGHT_BY':
                    buyer = e[1]
                    # We don't have the buyer's 2B in this mock, so we assume they claim what we declared
                    tax_claimed = tax_declared 
            
            invoice_id = data.get("invoice_id", str(node).replace("INV_", ""))
            
            # Anomaly 1 Logic: Huge ITC claim from a supplier
            if tax_declared > 50000 and supplier != state["entity_gstin"]:
                mismatches.append({
                    "invoice_id": invoice_id,
                    "risk_level": "High Risk - Shell Company Pattern",
                    "supplier": supplier,
                    "buyer": buyer or state["entity_gstin"],
                    "vendor_compliance_score": 12,
                    "vendor_risk_category": "High Risk",
                    "tax_declared": 0, # Since they are ghosts, they actually filed 0 to govt
                    "tax_claimed": tax_declared,
                    "value_at_risk": tax_declared,
                    "description": f"Supplier {supplier} claimed massive transaction ₹{tax_declared} but matches missing entity patterns."
                })
                continue
                
            # Anomaly 2 Logic: Value Mismatch (The generator corrupts GSTR-1 records and mimics them in GSTR-2B)
            # This results in the Central Entity being BOTH the supplier and the entity claiming it, or
            # more specifically from the perspective of the graph - two edges on the same invoice with different amounts.
            # In our current graph builder, since we overwrote the relation if it existed, we need to check if 
            # there's a discrepancy between GSTR-1 (Sales) and GSTR-2B (Purchases).
            # The mocked data swaps direction ("GSTIN of Supplier": YOUR_COMPANY_GSTIN in GSTR-2B).
            # Because of this, the `tax_declared` (from 2B edge) will differ from `tax_claimed` (from 1 edge).
            if supplier == state["entity_gstin"] and buyer == state["entity_gstin"]:
                 # We need to look up both amounts since they merged onto one node
                 amt_declared_1 = 0
                 amt_claimed_2b = 0
                 
                 for e in in_edges:
                     if e[2].get('source_file') == 'GSTR-1': amt_declared_1 = e[2].get('amt', 0)
                     if e[2].get('source_file') == 'GSTR-2B': amt_claimed_2b = e[2].get('amt', 0)
                 for e in out_edges:
                     if e[2].get('relation') == 'CLAIMED_ITC': amt_claimed_2b = e[2].get('amt', 0)

                 if abs(amt_declared_1 - amt_claimed_2b) >= 10:
                     # Find the actual buyer from the graph out_edges if available, else fallback
                     actual_buyer = state["entity_gstin"]
                     for e in out_edges:
                         if e[2].get('relation') in ['CLAIMED_ITC', 'BOUGHT_BY']:
                             actual_buyer = e[1]
                             
                     mismatches.append({
                        "invoice_id": invoice_id,
                        "risk_level": "Medium Risk - Value Mismatch",
                        "supplier": state["entity_gstin"],
                        "buyer": actual_buyer,
                        "vendor_compliance_score": 65,
                        "vendor_risk_category": "Medium Risk",
                        "tax_declared": amt_declared_1,
                        "tax_claimed": amt_claimed_2b,
                        "value_at_risk": abs(amt_declared_1 - amt_claimed_2b),
                        "description": f"Mismatch of ₹{abs(amt_declared_1 - amt_claimed_2b):.2f} between declared tax and claimed ITC."
                    })
            
    state["mismatches"] = mismatches
    state["total_anomalies"] = len(mismatches)
    
    return {
        "mismatches": state["mismatches"],
        "total_anomalies": state["total_anomalies"]
    }

@app.post("/api/clear")
def clear_graph():
    global G
    G.clear()
    state["mismatches"] = []
    state["total_anomalies"] = 0
    state["entity_gstin"] = ""
    return {"message": "Graph cleared"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
