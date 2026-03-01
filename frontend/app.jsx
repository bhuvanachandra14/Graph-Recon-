const { useState, useEffect, useRef, useCallback } = React;

const App = () => {
    // State hooks
    const [graphData, setGraphData] = useState({ nodes: [], links: [] });
    const [mismatches, setMismatches] = useState([]);
    const [stats, setStats] = useState({ total_anomalies: 0 });
    const [hoveredAudit, setHoveredAudit] = useState(null);
    const [showHighRiskOnly, setShowHighRiskOnly] = useState(false);

    const [entityGstin, setEntityGstin] = useState("");
    const [gstr1File, setGstr1File] = useState(null);
    const [gstr2bFile, setGstr2bFile] = useState(null);
    const [isUploading, setIsUploading] = useState(false);

    // API Route Base
    const API_BASE = "http://localhost:8000/api";

    // Refs for window sizing
    const fgRef = useRef();
    const [dimensions, setDimensions] = useState({ width: 800, height: 600 });

    useEffect(() => {
        const updateDimensions = () => {
            const container = document.getElementById("graph-bounds");
            if (container) {
                setDimensions({
                    width: container.clientWidth,
                    height: container.clientHeight
                });
            }
        };
        window.addEventListener('resize', updateDimensions);
        // initial measurement fallback delay
        setTimeout(updateDimensions, 100);
        return () => window.removeEventListener('resize', updateDimensions);
    }, []);

    const fetchGraphData = async () => {
        try {
            const res = await fetch(`${API_BASE}/graph-data`);
            const data = await res.json();
            setGraphData(data);
        } catch (err) {
            console.error("Failed to fetch graph:", err);
        }
    };

    const fetchReconciliation = async () => {
        try {
            const res = await fetch(`${API_BASE}/reconcile`);
            const data = await res.json();
            setMismatches(data.mismatches);
            setStats({ total_anomalies: data.total_anomalies });
        } catch (err) {
            console.error("Failed to fetch mismatches:", err);
        }
    };

    const handleUpload = async () => {
        if (!entityGstin) {
            alert("Please enter the Entity GSTIN first.");
            return;
        }
        if (!gstr1File && !gstr2bFile) {
            alert("Please select at least one file to upload.");
            return;
        }

        setIsUploading(true);
        const formData = new FormData();
        formData.append("entity_gstin", entityGstin);
        if (gstr1File) formData.append("gstr1_file", gstr1File);
        if (gstr2bFile) formData.append("gstr2b_file", gstr2bFile);

        try {
            const res = await fetch(`${API_BASE}/upload`, {
                method: "POST",
                body: formData
            });

            if (!res.ok) throw new Error(await res.text());

            // Re-fetch data
            await fetchReconciliation();
            await fetchGraphData();

            alert("Files processed successfully!");
        } catch (error) {
            console.error(error);
            alert("Error uploading files: " + error.message);
        } finally {
            setIsUploading(false);
        }
    };

    const handleClear = async () => {
        if (!confirm("Are you sure you want to clear the graph?")) return;
        try {
            await fetch(`${API_BASE}/clear`, { method: "POST" });
            setGraphData({ nodes: [], links: [] });
            setMismatches([]);
            setStats({ total_anomalies: 0 });
            setGstr1File(null);
            setGstr2bFile(null);
        } catch (e) {
            console.error(e);
        }
    }

    const downloadCSV = () => {
        if (mismatches.length === 0) {
            alert("No anomalies to download.");
            return;
        }

        // Define CSV Headers
        const headers = [
            "Invoice ID",
            "Risk Level",
            "Supplier GSTIN",
            "Buyer GSTIN",
            "Predictive Vendor Compliance Score",
            "Vendor Risk Category",
            "Tax Declared (Supplier)",
            "Tax Claimed (Buyer)",
            "Financial Discrepancy Amount",
            "Audit Trail Description"
        ];

        // Map data to rows
        const csvRows = mismatches.map(m => {
            const discrepancy = Math.abs((m.tax_claimed || 0) - (m.tax_declared || 0)).toFixed(2);
            return [
                m.invoice_id,
                `"${m.risk_level}"`, // Quote strings that might have commas
                m.supplier,
                m.buyer,
                m.vendor_compliance_score,
                m.vendor_risk_category,
                m.tax_declared || 0,
                m.tax_claimed || 0,
                discrepancy,
                `"${m.description}"`
            ].join(",");
        });

        const csvContent = [headers.join(","), ...csvRows].join("\n");

        // Trigger download
        const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.setAttribute("href", url);
        link.setAttribute("download", `Graph_Recon_Audit_Report_${new Date().getTime()}.csv`);
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
    };

    const displayData = React.useMemo(() => {
        if (!showHighRiskOnly) return graphData;

        const highRiskMismatches = mismatches.filter(m => m.risk_level.includes("High"));
        const highRiskInvoices = new Set(highRiskMismatches.map(m => `INV_${m.invoice_id}`));
        const highRiskTaxpayers = new Set();

        highRiskMismatches.forEach(m => {
            if (m.supplier) highRiskTaxpayers.add(m.supplier);
            if (m.buyer) highRiskTaxpayers.add(m.buyer);
            if (m.cycle_nodes) m.cycle_nodes.forEach(n => highRiskTaxpayers.add(n));
        });

        // Retain the middle invoices that connect the High Risk Circular Ring nodes
        graphData.links.forEach(link => {
            const sId = typeof link.source === 'object' ? link.source.id : link.source;
            const tId = typeof link.target === 'object' ? link.target.id : link.target;

            if (highRiskTaxpayers.has(sId) && tId.startsWith("INV_")) highRiskInvoices.add(tId);
            if (highRiskTaxpayers.has(tId) && sId.startsWith("INV_")) highRiskInvoices.add(sId);
        });

        const filteredNodes = graphData.nodes.filter(n =>
            highRiskInvoices.has(n.id) || highRiskTaxpayers.has(n.id)
        );

        const nodeIds = new Set(filteredNodes.map(n => n.id));
        const filteredLinks = graphData.links.filter(l => {
            const sId = typeof l.source === 'object' ? l.source.id : l.source;
            const tId = typeof l.target === 'object' ? l.target.id : l.target;
            return nodeIds.has(sId) && nodeIds.has(tId);
        });

        return { nodes: filteredNodes, links: filteredLinks };
    }, [graphData, mismatches, showHighRiskOnly]);

    // Node rendering configuration
    const getNodeColor = node => {
        if (hoveredAudit) {
            if (hoveredAudit.invoice_id === "CIRCULAR-RING") {
                if (hoveredAudit.cycle_nodes && hoveredAudit.cycle_nodes.includes(node.id)) return "#ef4444"; // Red for Ring
                return "rgba(100,100,100,0.15)";
            }

            const isInvoice = node.id === `INV_${hoveredAudit.invoice_id}`;
            const isSupplier = node.id === hoveredAudit.supplier;
            const isBuyer = node.id === hoveredAudit.buyer;

            if (isInvoice) return "#fcd34d"; // Highlight Yellow
            if (isSupplier || isBuyer) return "#f59e0b"; // Highlight Orange

            return "rgba(100,100,100,0.15)"; // Dim others
        }

        if (node.type === "Taxpayer") return "#8b5cf6"; // Purple
        return "#3b82f6"; // Blue for Invoice
    };

    const getNodeVal = node => {
        if (hoveredAudit) {
            if (hoveredAudit.invoice_id === "CIRCULAR-RING") {
                if (hoveredAudit.cycle_nodes && hoveredAudit.cycle_nodes.includes(node.id)) return 25; // Giant for Ring
            }
            const isInvoice = node.id === `INV_${hoveredAudit.invoice_id}`;
            const isSupplier = node.id === hoveredAudit.supplier;
            const isBuyer = node.id === hoveredAudit.buyer;

            if (isInvoice) return 12;
            if (isSupplier || isBuyer) return 20;
            return 5;
        }

        if (node.type === "Taxpayer") return 15;
        // Size invoices based on mismatch presence?
        return 5;
    };

    const getLinkColor = link => {
        if (hoveredAudit && hoveredAudit.invoice_id !== "CIRCULAR-RING") {
            const sourceId = typeof link.source === 'object' ? link.source.id : link.source;
            const targetId = typeof link.target === 'object' ? link.target.id : link.target;

            const isRelatedLink =
                (sourceId === hoveredAudit.supplier && targetId === `INV_${hoveredAudit.invoice_id}`) ||
                (sourceId === `INV_${hoveredAudit.invoice_id}` && targetId === hoveredAudit.buyer);

            if (isRelatedLink) return "#fcd34d";
            return "rgba(255,255,255,0.02)";
        }
        return "rgba(255,255,255,0.2)";
    };

    const getLinkWidth = link => {
        if (hoveredAudit && hoveredAudit.invoice_id !== "CIRCULAR-RING") {
            const sourceId = typeof link.source === 'object' ? link.source.id : link.source;
            const targetId = typeof link.target === 'object' ? link.target.id : link.target;

            const isRelatedLink =
                (sourceId === hoveredAudit.supplier && targetId === `INV_${hoveredAudit.invoice_id}`) ||
                (sourceId === `INV_${hoveredAudit.invoice_id}` && targetId === hoveredAudit.buyer);

            if (isRelatedLink) return 3;
        }
        return 1.5;
    };

    return (
        <div className="app-container">
            {/* Header */}
            <header className="top-nav">
                <div className="brand">
                    <img src="logo.png" alt="Logo" className="brand-logo" />
                    Graph Recon
                </div>
                <div style={{ color: 'var(--text-secondary)' }}>Real-time GST Knowledge Graph UI</div>
            </header>

            {/* Dashboard Workspace */}
            <main className="dashboard-grid">

                {/* Left Drawer */}
                <aside className="sidebar-panel">
                    <div className="glass-card">
                        <h2 className="card-title">Data Ingestion (Real CSV)</h2>
                        <div className="input-group">
                            <label className="input-label">Taxpayer GSTIN</label>
                            <input
                                type="text"
                                className="text-input"
                                placeholder="Enter 15-digit GSTIN"
                                value={entityGstin}
                                onChange={e => setEntityGstin(e.target.value)}
                            />
                        </div>

                        <div className="upload-zone" onClick={() => document.getElementById('gstr1').click()}>
                            <strong>{gstr1File ? gstr1File.name : "Select GSTR-1 CSV"}</strong>
                            <p>Upload specific Sales CSV</p>
                            <input
                                type="file"
                                id="gstr1"
                                accept=".csv"
                                style={{ display: 'none' }}
                                onChange={e => setGstr1File(e.target.files[0])}
                            />
                        </div>

                        <div className="upload-zone" onClick={() => document.getElementById('gstr2b').click()}>
                            <strong>{gstr2bFile ? gstr2bFile.name : "Select GSTR-2B CSV"}</strong>
                            <p>Upload specific ITC CSV</p>
                            <input
                                type="file"
                                id="gstr2b"
                                accept=".csv"
                                style={{ display: 'none' }}
                                onChange={e => setGstr2bFile(e.target.files[0])}
                            />
                        </div>

                        <button
                            className="btn-primary"
                            onClick={handleUpload}
                            disabled={isUploading}
                        >
                            {isUploading ? <span className="loader"></span> : "Process Data"}
                        </button>

                        <div style={{ marginTop: '1rem', textAlign: 'center' }}>
                            <a href="#" style={{ color: 'var(--text-secondary)', fontSize: '0.8rem' }} onClick={handleClear}>Clear Engine</a>
                        </div>
                    </div>
                </aside>

                {/* Center Graph Pane */}
                <section className="graph-container" id="graph-bounds" style={{ position: 'relative' }}>

                    {/* Floating Controls Sidebar */}
                    <div style={{
                        position: 'absolute', top: 20, left: 20, zIndex: 10,
                        background: 'rgba(20, 20, 25, 0.85)', padding: '1rem',
                        borderRadius: '8px', border: '1px solid rgba(255,255,255,0.1)',
                        backdropFilter: 'blur(10px)'
                    }}>
                        <h3 style={{ margin: '0 0 12px 0', fontSize: '0.85rem', color: '#fff', textTransform: 'uppercase', letterSpacing: '1px' }}>Graph Filters</h3>
                        <label style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '0.85rem', color: '#cbd5e1', cursor: 'pointer' }}>
                            <input
                                type="checkbox"
                                checked={showHighRiskOnly}
                                onChange={e => setShowHighRiskOnly(e.target.checked)}
                                style={{ accentColor: '#ef4444', width: '16px', height: '16px' }}
                            />
                            Highlight High-Risk Subgraph
                        </label>
                    </div>

                    <ForceGraph2D
                        ref={fgRef}
                        width={dimensions.width}
                        height={dimensions.height}
                        graphData={displayData}
                        nodeLabel="id"
                        nodeCanvasObject={(node, ctx, globalScale) => {
                            // 1. Determine size and color
                            const size = getNodeVal(node);
                            const color = getNodeColor(node);

                            // 2. Draw the Circle Node
                            ctx.beginPath();
                            ctx.arc(node.x, node.y, size, 0, 2 * Math.PI, false);
                            ctx.fillStyle = color;
                            ctx.fill();

                            // 3. Draw Text if Highlighted
                            let isHighlighted = false;
                            if (hoveredAudit) {
                                if (hoveredAudit.invoice_id === "CIRCULAR-RING") {
                                    isHighlighted = hoveredAudit.cycle_nodes && hoveredAudit.cycle_nodes.includes(node.id);
                                } else {
                                    isHighlighted =
                                        node.id === `INV_${hoveredAudit.invoice_id}` ||
                                        node.id === hoveredAudit.supplier ||
                                        node.id === hoveredAudit.buyer;
                                }
                            }

                            if (isHighlighted) {
                                const label = node.id.replace("INV_", ""); // Clean up UI label
                                const fontSize = 12 / globalScale;
                                ctx.font = `bold ${fontSize}px Sans-Serif`;
                                const textWidth = ctx.measureText(label).width;
                                const bckgDimensions = [textWidth, fontSize].map(n => n + fontSize * 0.2);

                                // Background Box
                                ctx.fillStyle = 'rgba(0, 0, 0, 0.8)';
                                ctx.fillRect(node.x - bckgDimensions[0] / 2, node.y + size + 2, bckgDimensions[0], bckgDimensions[1]);

                                // Text
                                ctx.textAlign = 'center';
                                ctx.textBaseline = 'middle';
                                ctx.fillStyle = '#ffffff';
                                ctx.fillText(label, node.x, node.y + size + 2 + bckgDimensions[1] / 2);
                            }
                        }}
                        linkColor={getLinkColor}
                        linkWidth={getLinkWidth}
                        linkDirectionalArrowLength={3.5}
                        linkDirectionalArrowRelPos={1}
                        backgroundColor="#000000"
                        onNodeClick={node => {
                            // Focus on node click
                            fgRef.current.centerAt(node.x, node.y, 1000);
                            fgRef.current.zoom(8, 2000);
                        }}
                    />

                    {graphData.nodes.length === 0 && (
                        <div style={{
                            position: 'absolute', top: '50%', left: '50%',
                            transform: 'translate(-50%, -50%)', color: 'var(--text-secondary)',
                            pointerEvents: 'none'
                        }}>
                            Upload standard GSTR CSVs to render the graph nodes.
                        </div>
                    )}
                </section>

                {/* Right Panel: Audit Trails */}
                <aside className="sidebar-panel" style={{ borderLeft: '1px solid var(--border-color)', borderRight: 'none' }}>
                    <div className="glass-card" style={{ flex: 1, overflowY: 'auto' }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.5rem' }}>
                            <h2 className="card-title" style={{ marginBottom: 0 }}>Explainable Audit Trails</h2>
                            {mismatches.length > 0 && (
                                <button
                                    onClick={downloadCSV}
                                    style={{
                                        background: 'rgba(56, 189, 248, 0.15)',
                                        border: '1px solid rgba(56, 189, 248, 0.4)',
                                        color: '#38bdf8',
                                        padding: '5px 10px',
                                        borderRadius: '6px',
                                        cursor: 'pointer',
                                        fontSize: '0.8rem',
                                        fontWeight: '600',
                                        display: 'flex',
                                        alignItems: 'center',
                                        gap: '6px',
                                        transition: 'all 0.2s',
                                    }}
                                    onMouseOver={(e) => e.currentTarget.style.background = 'rgba(56, 189, 248, 0.3)'}
                                    onMouseOut={(e) => e.currentTarget.style.background = 'rgba(56, 189, 248, 0.15)'}
                                >
                                    <svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg>
                                    Export CSV
                                </button>
                            )}
                        </div>

                        <div className="stats-grid">
                            <div className="stat-box">
                                <div className="stat-value">{stats.total_anomalies}</div>
                                <div className="stat-label">Detected Anomalies</div>
                            </div>
                            <div className="stat-box">
                                <div className="stat-value">{graphData.nodes.length}</div>
                                <div className="stat-label">Graph Nodes</div>
                            </div>
                        </div>

                        <div className="audit-list">
                            {mismatches.length === 0 ? (
                                <p style={{ color: 'var(--text-secondary)', textAlign: 'center', fontSize: '0.9rem' }}>No anomalies detected.</p>
                            ) : mismatches.map((mismatch, idx) => {
                                const isHigh = mismatch.risk_level.includes("High");
                                const isMed = mismatch.risk_level.includes("Medium");
                                const clsRisk = isHigh ? "risk-high" : (isMed ? "risk-medium" : "risk-low");

                                return (
                                    <div
                                        key={idx}
                                        className={`audit-item ${clsRisk}`}
                                        style={{
                                            transition: 'all 0.2s ease-in-out',
                                            transform: hoveredAudit?.invoice_id === mismatch.invoice_id ? 'translateY(-2px)' : 'none',
                                            boxShadow: hoveredAudit?.invoice_id === mismatch.invoice_id ? '0 8px 30px rgba(0,0,0,0.4)' : 'none'
                                        }}
                                        onMouseEnter={() => {
                                            setHoveredAudit(mismatch);
                                        }}
                                        onMouseLeave={() => setHoveredAudit(null)}
                                        onClick={() => {
                                            if (mismatch.invoice_id === "CIRCULAR-RING" && mismatch.cycle_nodes) {
                                                // Pan to first node in cycle
                                                const targetNode = displayData.nodes.find(n => n.id === mismatch.cycle_nodes[0]);
                                                if (targetNode && fgRef.current) {
                                                    fgRef.current.centerAt(targetNode.x, targetNode.y, 800);
                                                    fgRef.current.zoom(3, 800);
                                                }
                                            } else {
                                                const nodeId = `INV_${mismatch.invoice_id}`;
                                                const targetNode = displayData.nodes.find(n => n.id === nodeId);
                                                if (targetNode && fgRef.current) {
                                                    fgRef.current.centerAt(targetNode.x, targetNode.y, 800);
                                                    fgRef.current.zoom(5, 800);
                                                }
                                            }
                                        }}
                                    >
                                        <div className="audit-header">
                                            <span className="audit-id">{mismatch.invoice_id}</span>
                                            <span className="audit-risk">{mismatch.risk_level}</span>
                                        </div>
                                        <div className="audit-desc">
                                            {mismatch.description}
                                        </div>

                                        <div style={{
                                            marginTop: '0.75rem',
                                            padding: '0.5rem 0.75rem',
                                            background: mismatch.vendor_risk_category === "High Risk" ? 'rgba(239, 68, 68, 0.1)' : 'rgba(59, 130, 246, 0.1)',
                                            borderLeft: mismatch.vendor_risk_category === "High Risk" ? '3px solid #ef4444' : '3px solid #3b82f6',
                                            borderRadius: '4px',
                                            fontSize: '0.85rem'
                                        }}>
                                            <span style={{ color: 'var(--text-secondary)' }}>Predictive Vendor Compliance: </span>
                                            <strong style={{
                                                color: mismatch.vendor_risk_category === "High Risk" ? '#ef4444' :
                                                    (mismatch.vendor_risk_category === "Medium Risk" ? '#f59e0b' : '#10b981')
                                            }}>
                                                {mismatch.vendor_compliance_score}/100 ({mismatch.vendor_risk_category})
                                            </strong>
                                        </div>

                                        {/* Explicit Math Breakdown */}
                                        {mismatch.invoice_id !== "CIRCULAR-RING" && (mismatch.tax_claimed !== undefined || mismatch.tax_declared !== undefined) && (
                                            <div style={{
                                                marginTop: '1.25rem',
                                                padding: '1rem',
                                                background: 'rgba(0,0,0,0.4)',
                                                borderRadius: '8px',
                                                border: '1px solid rgba(255,255,255,0.05)',
                                                fontFamily: 'monospace',
                                                fontSize: '0.95rem'
                                            }}>
                                                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '8px' }}>
                                                    <span style={{ color: 'var(--text-secondary)' }}>Tax Declared (Supplier: {mismatch.supplier || 'Unknown'}):</span>
                                                    <span style={{ fontWeight: '600' }}>₹{mismatch.tax_declared?.toFixed(2) || '0.00'}</span>
                                                </div>
                                                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '12px' }}>
                                                    <span style={{ color: 'var(--text-secondary)' }}>Tax Claimed (Buyer: {mismatch.buyer || 'Unknown'}):</span>
                                                    <span style={{ fontWeight: '600' }}>₹{mismatch.tax_claimed?.toFixed(2) || '0.00'}</span>
                                                </div>
                                                <div style={{
                                                    display: 'flex',
                                                    justifyContent: 'space-between',
                                                    alignItems: 'center',
                                                    borderTop: '1px dashed rgba(255,255,255,0.2)',
                                                    paddingTop: '12px',
                                                    marginTop: '4px'
                                                }}>
                                                    <span style={{ color: 'var(--text-secondary)', fontWeight: 'bold' }}>Discrepancy:</span>
                                                    <span style={{
                                                        color: mismatch.value_at_risk > 0 ? '#111827' : 'var(--status-low)',
                                                        background: mismatch.value_at_risk > 0 ? '#fcd34d' : 'transparent',
                                                        padding: mismatch.value_at_risk > 0 ? '4px 12px' : '0',
                                                        borderRadius: '6px',
                                                        fontWeight: 'bold',
                                                        fontSize: '1.1rem',
                                                        boxShadow: mismatch.value_at_risk > 0 ? '0 0 10px rgba(252, 211, 77, 0.4)' : 'none'
                                                    }}>
                                                        ₹{Math.abs((mismatch.tax_claimed || 0) - (mismatch.tax_declared || 0)).toFixed(2)}
                                                    </span>
                                                </div>
                                            </div>
                                        )}
                                    </div>
                                );
                            })}
                        </div>
                    </div>
                </aside>


            </main>
        </div>
    );
};

const root = ReactDOM.createRoot(document.getElementById("root"));
root.render(<App />);
