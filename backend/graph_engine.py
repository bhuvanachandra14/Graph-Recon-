import networkx as nx
from typing import List, Dict

class GSTGraphEngine:
    def __init__(self):
        self.graph = nx.MultiDiGraph()

    def add_taxpayer(self, gstin: str):
        if not self.graph.has_node(gstin):
            self.graph.add_node(gstin, type="Taxpayer", gstin=gstin)

    def process_invoices(self, invoices: List[Dict]):
        """
        Process parsed invoices (from GSTR-1 or GSTR-2B) into the knowledge graph.
        """
        for inv in invoices:
            sup_gstin = inv["supplier_gstin"]
            buy_gstin = inv["buyer_gstin"]
            inv_id = inv["invoice_id"]
            
            # Add taxpayers if they don't exist
            self.add_taxpayer(sup_gstin)
            self.add_taxpayer(buy_gstin)

            # The invoice Node
            # We construct a unique ID based solely on invoice number for the hackathon demo to 
            # ensure GSTR-1 and GSTR-2B invoices with the same number perfectly overlap
            node_id = f"INV_{inv_id}"

            if not self.graph.has_node(node_id):
                self.graph.add_node(node_id, 
                                    type="Invoice",
                                    invoice_id=inv_id,
                                    date=inv["invoice_date"],
                                    # store specific source details
                                    gstr1_details=None,
                                    gstr2b_details=None)

            # Update the invoice node with the source details
            if inv["type"] == "GSTR-1":
                self.graph.nodes[node_id]["gstr1_details"] = inv
            elif inv["type"] == "GSTR-2B":
                self.graph.nodes[node_id]["gstr2b_details"] = inv

            # Create Relationships
            # Supplier ISSUED Invoice
            if not self.graph.has_edge(sup_gstin, node_id, key="ISSUED"):
                self.graph.add_edge(sup_gstin, node_id, key="ISSUED", relation="ISSUED")
            
            # Invoice BILLED_TO Buyer
            if not self.graph.has_edge(node_id, buy_gstin, key="BILLED_TO"):
                self.graph.add_edge(node_id, buy_gstin, key="BILLED_TO", relation="BILLED_TO")

    def run_reconciliation(self) -> List[Dict]:
        """
        Identifies mismatches across the graph (GSTR-1 vs GSTR-2B validations)
        """
        mismatches = []
        for node, data in self.graph.nodes(data=True):
            if data.get("type") == "Invoice":
                g1 = data.get("gstr1_details")
                g2b = data.get("gstr2b_details")

                invoice_id = data.get("invoice_id")
                
                # Case 1: Missing in GSTR-1 (Supplier hasn't filed, but buyer claims ITC)
                if g2b and not g1:
                    mismatches.append({
                        "invoice_id": invoice_id,
                        "supplier": g2b["supplier_gstin"],
                        "buyer": g2b["buyer_gstin"],
                        "risk_level": "High - Ghost ITC",
                        "description": "Invoice claimed in GSTR-2B but not filed by Supplier in GSTR-1.",
                        "value_at_risk": g2b["total_tax"],
                        "tax_claimed": g2b["total_tax"],
                        "tax_declared": 0
                    })
                
                # Case 2: Missing in GSTR-2B (Supplier filed, but buyer hasn't received ITC - usually timing or amendment)
                elif g1 and not g2b:
                     mismatches.append({
                        "invoice_id": invoice_id,
                        "supplier": g1["supplier_gstin"],
                        "buyer": g1["buyer_gstin"],
                        "risk_level": "Low - Unclaimed ITC",
                        "description": "Invoice filed in GSTR-1 but buyer has not yet claimed ITC in GSTR-2B.",
                        "value_at_risk": 0,
                        "tax_claimed": 0,
                        "tax_declared": g1["total_tax"]
                    })
                
                # Case 3: Value Mismatch (Tax declared by supplier != Tax claimed by buyer)
                elif g1 and g2b:
                    if abs(g1["total_tax"] - g2b["total_tax"]) > 1.0: # 1 Rupee tolerance
                        mismatches.append({
                            "invoice_id": invoice_id,
                            "supplier": g1["supplier_gstin"],
                            "buyer": g1["buyer_gstin"],
                            "risk_level": "Medium - Value Mismatch",
                            "description": "Tax claimed by Buyer does not match Tax declared by Supplier.",
                            "value_at_risk": abs(g1["total_tax"] - g2b["total_tax"]),
                            "tax_claimed": g2b["total_tax"],
                            "tax_declared": g1["total_tax"]
                        })

        # --- CIRCULAR TRADING RING DETECTOR ---
        # 1. Build a simplified directed graph of just Taxpayer-to-Taxpayer edges
        taxpayer_graph = nx.DiGraph()
        for u, v, data in self.graph.edges(data=True):
            if data.get("relation") == "ISSUED":
                # u is Supplier. v is Invoice. Find the associated Buyer
                for _, buyer, b_data in self.graph.out_edges(v, data=True):
                    if b_data.get("relation") == "BILLED_TO":
                        taxpayer_graph.add_edge(u, buyer)
        
        # 2. Find rings (cycles > 1 hop)
        try:
            cycles = list(nx.simple_cycles(taxpayer_graph))
            for cycle in cycles:
                if len(cycle) > 1: # Ignore self-billing forms
                    mismatches.append({
                        "invoice_id": "CIRCULAR-RING",
                        "supplier": cycle[0], # Anchor point
                        "buyer": cycle[-1],
                        "risk_level": "High - Circular Trading",
                        "description": f"Circular trading fraud ring detected bridging nodes: {' ➔ '.join(cycle)} ➔ {cycle[0]}.",
                        "value_at_risk": 0,
                        "tax_claimed": 0,
                        "tax_declared": 0,
                        "cycle_nodes": cycle # Pass array to the frontend so it can highlight the loop
                    })
        except Exception as e:
            pass # Failsafe incase graph is too massive for simple_cycles to compute inline


        # --- PREDICTIVE VENDOR COMPLIANCE RISK MODEL ---
        # 1. Initialize all taxpayers with a perfect score
        for node, data in self.graph.nodes(data=True):
            if data.get("type") == "Taxpayer":
                self.graph.nodes[node]["compliance_score"] = 100
                self.graph.nodes[node]["risk_category"] = "Low Risk"

        # 2. Deduct points based on anomalies
        for m in mismatches:
            # If circular ring, penalize ALL nodes in the ring heavily
            if m.get("invoice_id") == "CIRCULAR-RING" and m.get("cycle_nodes"):
                for t_node in m["cycle_nodes"]:
                    if self.graph.has_node(t_node):
                        self.graph.nodes[t_node]["compliance_score"] -= 75
            else:
                supplier_node = m["supplier"]
                if self.graph.has_node(supplier_node):
                    if "High" in m["risk_level"]:
                        self.graph.nodes[supplier_node]["compliance_score"] -= 75 # Massive penalty for Ghost ITC
                    elif "Medium" in m["risk_level"]:
                        self.graph.nodes[supplier_node]["compliance_score"] -= 15
                    elif "Low" in m["risk_level"]:
                        self.graph.nodes[supplier_node]["compliance_score"] -= 2
                    
        # 3. Categorize the scores
        for node, data in self.graph.nodes(data=True):
            if data.get("type") == "Taxpayer":
                score = data.get("compliance_score", 100)
                if score < 40:
                    self.graph.nodes[node]["risk_category"] = "High Risk"
                elif score < 80:
                    self.graph.nodes[node]["risk_category"] = "Medium Risk"
                else:
                    self.graph.nodes[node]["risk_category"] = "Low Risk"

        # 4. Attach the calculated vendor risk back to the mismatch payload for the UI
        for m in mismatches:
            supplier_node = m["supplier"]
            if self.graph.has_node(supplier_node):
                m["vendor_risk_category"] = self.graph.nodes[supplier_node]["risk_category"]
                m["vendor_compliance_score"] = self.graph.nodes[supplier_node]["compliance_score"]
            else:
                m["vendor_risk_category"] = "Unknown"
                m["vendor_compliance_score"] = 100

        return mismatches

    def get_graph_data_for_ui(self) -> Dict:
        """
        Exports the graph to a format that react-force-graph can swallow (nodes, links)
        """
        nodes = []
        for n, data in self.graph.nodes(data=True):
            node_obj = {"id": n, "label": n}
            node_obj.update(data)
            nodes.append(node_obj)
            
        links = []
        for u, v, k, data in self.graph.edges(data=True, keys=True):
            links.append({
                "source": u,
                "target": v,
                "relation": data.get("relation", k)
            })
            
        return {"nodes": nodes, "links": links}
