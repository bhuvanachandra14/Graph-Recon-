from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from typing import List, Optional
import os
import shutil

from data_ingestion import parse_gstr1_csv, parse_gstr2b_csv
from graph_engine import GSTGraphEngine

app = FastAPI(title="GST Knowledge Graph API")

# Enable CORS for the frontend React dashboard
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory graph for demonstration purposes
engine = GSTGraphEngine()

UPLOAD_DIR = "/tmp/gst_uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

@app.post("/api/upload")
async def upload_gst_files(
    entity_gstin: str = Form(...),
    gstr1_file: Optional[UploadFile] = File(None),
    gstr2b_file: Optional[UploadFile] = File(None)
):
    """
    Upload real GSTR-1 and GSTR-2B CSVs to be processed into the graph.
    `entity_gstin` is the GSTIN of the taxpayer whose data is being uploaded.
    """
    results = {"ingested_gstr1": 0, "ingested_gstr2b": 0}
    
    # Process GSTR-1 (Sales)
    if gstr1_file:
        file_path = os.path.join(UPLOAD_DIR, f"gstr1_{entity_gstin}.csv")
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(gstr1_file.file, buffer)
        
        try:
            invoices = parse_gstr1_csv(file_path, supplier_gstin=entity_gstin)
            engine.process_invoices(invoices)
            results["ingested_gstr1"] = len(invoices)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Error parsing GSTR-1: {str(e)}")

    # Process GSTR-2B (Purchases / Input Tax Credit)
    if gstr2b_file:
        file_path = os.path.join(UPLOAD_DIR, f"gstr2b_{entity_gstin}.csv")
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(gstr2b_file.file, buffer)
            
        try:
            invoices = parse_gstr2b_csv(file_path, buyer_gstin=entity_gstin)
            engine.process_invoices(invoices)
            results["ingested_gstr2b"] = len(invoices)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Error parsing GSTR-2B: {str(e)}")

    return {"message": "Upload & Ingestion successful", "results": results}

@app.get("/api/reconcile")
def get_reconciliation_results():
    """
    Runs the multi-hop traversal and mismatch identification logic over the graph.
    """
    mismatches = engine.run_reconciliation()
    return {
        "mismatches": mismatches,
        "total_anomalies": len(mismatches)
    }

@app.get("/api/graph-data")
def get_graph_data():
    """
    Returns the node/edge network payload for React Force Graph
    """
    return engine.get_graph_data_for_ui()

@app.post("/api/clear")
def clear_graph():
    """Reset the engine for testing new files and wipe the cache"""
    global engine
    engine = GSTGraphEngine()
    
    # Wipe the cached uploads directory
    for f in os.listdir(UPLOAD_DIR):
        file_path = os.path.join(UPLOAD_DIR, f)
        if os.path.isfile(file_path):
            os.remove(file_path)
            
    return {"message": "Knowledge graph and file cache cleared"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
