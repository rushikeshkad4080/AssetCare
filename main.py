from fastapi import FastAPI, UploadFile, File, HTTPException
import pandas as pd
import time
import networkx as nx

app = FastAPI()

from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


REQUIRED_COLUMNS = {
    "transaction_id",
    "sender_id",
    "receiver_id",
    "amount",
    "timestamp"
}

@app.post("/upload")
async def upload_csv(file: UploadFile = File(...)):
    start_time = time.time()

    if not file.filename.endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only CSV files are allowed")

    try:
        df = pd.read_csv(file.file)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid CSV format")

    if not REQUIRED_COLUMNS.issubset(df.columns):
        raise HTTPException(
            status_code=400,
            detail=f"CSV must contain columns: {REQUIRED_COLUMNS}"
        )

    df["timestamp"] = pd.to_datetime(df["timestamp"])

    # ---------------- GRAPH BUILD ----------------
    G = nx.DiGraph()

    for _, row in df.iterrows():
        G.add_edge(
            row["sender_id"],
            row["receiver_id"],
            amount=row["amount"],
            timestamp=row["timestamp"]
        )

    total_accounts = G.number_of_nodes()

    # ---------------- ACCOUNT STATISTICS (FALSE POSITIVE CONTROL) ----------------
    account_stats = {}

    df_sorted = df.sort_values("timestamp")

    for account in G.nodes():
        in_deg = G.in_degree(account)
        out_deg = G.out_degree(account)
        total_tx = in_deg + out_deg

        related_rows = df_sorted[
            (df_sorted["sender_id"] == account) |
            (df_sorted["receiver_id"] == account)
        ]

        if not related_rows.empty:
            active_days = (
                related_rows["timestamp"].max() -
                related_rows["timestamp"].min()
            ).days
        else:
            active_days = 0

        unique_counterparties = len(
            set(related_rows["sender_id"]).union(
                set(related_rows["receiver_id"])
            )
        )

        account_stats[account] = {
            "total_tx": total_tx,
            "in_deg": in_deg,
            "out_deg": out_deg,
            "active_days": active_days,
            "unique_counterparties": unique_counterparties,
            "merchant_like": False,
            "payroll_like": False
        }

        # ---- Merchant-like Heuristic ----
        if (
            total_tx >= 8 and
            unique_counterparties >= 8 and
            active_days >= 1
        ):
            

            account_stats[account]["merchant_like"] = True

        # ---- Payroll-like Heuristic ----
        if out_deg > 15 and active_days > 21:
            account_stats[account]["payroll_like"] = True


    fraud_rings = []
    account_map = {}
    ring_counter = 1

    def is_passthrough(node):
        stats = account_stats.get(node, {})
        return (
            G.in_degree(node) >= 1 and
            G.out_degree(node) >= 1 and
            stats.get("total_tx", 0) <= 6
        )
    

    # ---------------- SCC-BASED CYCLE DETECTION ----------------

    for component in nx.strongly_connected_components(G):

        if 3 <= len(component) <= 8:



            ring_id = f"RING_{ring_counter:03d}"

            members = sorted(list(component))

            fraud_rings.append({
                "ring_id": ring_id,
                "member_accounts": members,
                "pattern_type": "cycle",
                "risk_score": 90.0
            })

            for account in members:

                if account not in account_map:
                    account_map[account] = {
                        "patterns": set(),
                        "ring_ids": set(),
                        "score": 0.0
                    }

                account_map[account]["patterns"].add(
                    f"cycle_length_{len(members)}"
                )
                account_map[account]["ring_ids"].add(ring_id)
                if account_stats.get(account, {}).get("merchant_like"):
                    account_map[account]["score"] += 10.0
                else:
                    account_map[account]["score"] += 40.0


            ring_counter += 1
       

    # ---------------- SMURFING DETECTION ----------------
    
   

    # # ---- FAN-IN (Sliding 72-hour Window + Merchant Control) ----
    time_window = pd.Timedelta(hours=72)

    for receiver, group in df_sorted.groupby("receiver_id"):

        # Skip merchant-like accounts
        stats = account_stats.get(receiver, {})

        # Skip if looks like business aggregator
        if stats.get("merchant_like") or stats.get("unique_counterparties", 0) > 15:
            continue

        if len(group) <10:
            continue

        group = group.sort_values("timestamp").reset_index(drop=True)

        start = 0
        for end in range(len(group)):

            while (
                group.loc[end, "timestamp"] - group.loc[start, "timestamp"]
            ) > time_window:
                start += 1

            window = group.loc[start:end]

            unique_senders = window["sender_id"].nunique()

            if unique_senders >= 10:

                ring_id = f"RING_{ring_counter:03d}"
                members = list(window["sender_id"].unique()) + [receiver]

                fraud_rings.append({
                    "ring_id": ring_id,
                    "member_accounts": members,
                    "pattern_type": "fan_in",
                    "risk_score": 85.0
                })

                for account in members:
                    if account not in account_map:
                        account_map[account] = {
                            "patterns": set(),
                            "ring_ids": set(),
                            "score": 0.0
                        }

                    account_map[account]["patterns"].add("fan_in")
                    account_map[account]["ring_ids"].add(ring_id)
                    account_map[account]["score"] += 35.0

                ring_counter += 1
                break


    # ---- FAN-OUT (Sliding 72-hour Window + Payroll Control) ----
    for sender, group in df_sorted.groupby("sender_id"):

        # Skip payroll-like accounts
        if account_stats.get(sender, {}).get("payroll_like"):
            continue

        if len(group) < 10:
            continue

        group = group.sort_values("timestamp").reset_index(drop=True)

        start = 0
        for end in range(len(group)):

            while (
                group.loc[end, "timestamp"] - group.loc[start, "timestamp"]
            ) > time_window:
                start += 1

            window = group.loc[start:end]

            unique_receivers = window["receiver_id"].nunique()

            if unique_receivers >= 10:

                ring_id = f"RING_{ring_counter:03d}"
                members = [sender] + list(window["receiver_id"].unique())

                fraud_rings.append({
                    "ring_id": ring_id,
                    "member_accounts": members,
                    "pattern_type": "fan_out",
                    "risk_score": 85.0
                })

                for account in members:
                    if account not in account_map:
                        account_map[account] = {
                            "patterns": set(),
                            "ring_ids": set(),
                            "score": 0.0
                        }

                    account_map[account]["patterns"].add("fan_out")
                    account_map[account]["ring_ids"].add(ring_id)
                    account_map[account]["score"] += 35.0

                ring_counter += 1
                break
    
    def is_passthrough(node):
        stats = account_stats.get(node, {})
        return (
            G.in_degree(node) >= 1 and
            G.out_degree(node) >= 1 and
            stats.get("total_tx", 0) <= 6
        )


    # ---------------- ADVANCED LAYERED SHELL DETECTION ----------------

    time_window = pd.Timedelta(hours=48)

    for origin in G.nodes():

        # Origin must distribute funds
        if G.out_degree(origin) < 3:
            continue

        layer1 = list(G.successors(origin))
        layer1 = [n for n in layer1 if is_passthrough(n)]

        if len(layer1) < 3 or len(layer1) > 15:
            continue

        layer2 = []
        for node in layer1:
            layer2.extend(list(G.successors(node)))

        layer2 = list(set(layer2))
        layer2 = [n for n in layer2 if is_passthrough(n)]

        if len(layer2) < 3:
            continue

        # Collect timestamps and amounts across origin → layer1 → layer2
        timestamps = []
        amounts = []
        valid_flow = True

        for l1 in layer1:
            edge_data = G.get_edge_data(origin, l1)
            if not edge_data:
                valid_flow = False
                break
            timestamps.append(edge_data["timestamp"])
            amounts.append(edge_data["amount"])

        for l1 in layer1:
            for l2 in G.successors(l1):
                if l2 in layer2:
                    edge_data = G.get_edge_data(l1, l2)
                    if edge_data:
                        timestamps.append(edge_data["timestamp"])
                        amounts.append(edge_data["amount"])

        if not valid_flow or not timestamps:
            continue

        # Time proximity check
        if max(timestamps) - min(timestamps) > time_window:
            continue

        # Amount similarity check (30% tolerance)
        if max(amounts) - min(amounts) > 0.3 * max(amounts):
            continue

        # Create ring
        ring_id = f"RING_{ring_counter:03d}"

        members = list(set([origin] + layer1 + layer2))

        fraud_rings.append({
            "ring_id": ring_id,
            "member_accounts": members,
            "pattern_type": "layered_shell",
            "risk_score": 88.0
        })

        for account in members:
            if account not in account_map:
                account_map[account] = {
                    "patterns": set(),
                    "ring_ids": set(),
                    "score": 0.0
                }

            account_map[account]["patterns"].add("layered_shell")
            account_map[account]["ring_ids"].add(ring_id)
            account_map[account]["score"] += 30.0

        ring_counter += 1



                  
   # ---------------- VELOCITY LEVEL DETECTION ----------------

    velocity_window_hours = 24

    for account in G.nodes():

        account_tx = df[
            (df["sender_id"] == account) |
            (df["receiver_id"] == account)
        ].sort_values("timestamp")

        if len(account_tx) < 4 :
            continue

        timestamps = account_tx["timestamp"].tolist()

        for i in range(len(timestamps)):

            window_count = 1
            window_start = timestamps[i]


            for j in range(i + 1, len(timestamps)):
                if (timestamps[j] - window_start).total_seconds()<= velocity_window_hours * 3600:
                    window_count += 1
                else:
                    break

            if window_count >= 10:
                level = "velocity_high"
                score_add = 30.0
            elif window_count >= 7:
                level = "velocity_medium"
                score_add = 20.0
            elif window_count >= 4:
                level = "velocity_low"
                score_add = 10.0
            else:
                continue

            if account not in account_map:
                account_map[account] = {
                    "patterns": set(),
                    "ring_ids": set(),
                    "score": 0.0
                }

            account_map[account]["patterns"].add(level)
            account_map[account]["score"] += score_add

            break  # prevent multiple velocity labels for same account

  
    # ---------------- BUILD FINAL SUSPICIOUS LIST ----------------
    suspicious_accounts = []
    final_scores = {}


    for account_id, data in account_map.items():
        raw_score = data["score"]

        if account_stats.get(account_id, {}).get("merchant_like"):
           raw_score *= 0.3

        if account_stats.get(account_id, {}).get("payroll_like"):
            raw_score -= 25.0

        if account_stats.get(account_id, {}).get("active_days", 0) > 30:
            raw_score -= 10.0

        final_score = max(0.0, min(100.0, raw_score))

        if account_stats.get(account_id, {}).get("merchant_like"):
            continue


        final_scores[account_id] = final_score

        suspicious_accounts.append({
            "account_id": account_id,
            "suspicion_score": round(final_score, 2),
            "detected_patterns": sorted(list(data["patterns"])),
            "ring_ids": list(data["ring_ids"])

        })

    suspicious_accounts = sorted(
        suspicious_accounts,
        key=lambda x: x["suspicion_score"],
        reverse=True
    )

    processing_time = round(time.time() - start_time, 3)

    graph_nodes = []
    graph_edges = []

    for node in G.nodes():
        risk_score = final_scores.get(node, 0.0)


        graph_nodes.append({
            "data": {
                "id": node,
                "risk": round(min(100.0, risk_score), 2),
                "suspicious": node in final_scores

            }
        })

    for source, target in G.edges():
        graph_edges.append({
            "data": {
                "source": source,
                "target": target
            }
        })


    response = {
        "suspicious_accounts": suspicious_accounts,
        "fraud_rings": fraud_rings,
        "summary": {
            "total_accounts_analyzed": total_accounts,
            "suspicious_accounts_flagged": len(suspicious_accounts),
            "fraud_rings_detected": len(fraud_rings),
            "processing_time_seconds": processing_time
        }
    }   
    return response
