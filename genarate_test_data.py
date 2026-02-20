import pandas as pd
import random
from datetime import datetime, timedelta
import uuid

random.seed(42)

# Create 400 normal accounts
accounts = [f"ACC_{i:05d}" for i in range(400)]
rows = []

base_time = datetime(2024, 1, 1)

def random_time():
    return base_time + timedelta(hours=random.randint(0, 300))

# ---------------- NORMAL TRANSACTIONS (~1300) ----------------
for _ in range(1300):
    sender = random.choice(accounts)
    receiver = random.choice(accounts)

    if sender != receiver:
        rows.append({
            "transaction_id": str(uuid.uuid4()),
            "sender_id": sender,
            "receiver_id": receiver,
            "amount": round(random.uniform(100, 5000), 2),
            "timestamp": random_time()
        })

# ---------------- CYCLE FRAUD ----------------
cycle_accounts = ["ACC_C1", "ACC_C2", "ACC_C3"]
for i in range(3):
    rows.append({
        "transaction_id": str(uuid.uuid4()),
        "sender_id": cycle_accounts[i],
        "receiver_id": cycle_accounts[(i+1) % 3],
        "amount": 2500,
        "timestamp": base_time + timedelta(hours=10)
    })

# ---------------- FAN-IN FRAUD ----------------
fan_in_receiver = "ACC_FI_MAIN"
for i in range(12):
    rows.append({
        "transaction_id": str(uuid.uuid4()),
        "sender_id": f"ACC_FI_{i}",
        "receiver_id": fan_in_receiver,
        "amount": 300,
        "timestamp": base_time + timedelta(hours=20 + i)
    })

# ---------------- FAN-OUT FRAUD ----------------
fan_out_sender = "ACC_FO_MAIN"
for i in range(12):
    rows.append({
        "transaction_id": str(uuid.uuid4()),
        "sender_id": fan_out_sender,
        "receiver_id": f"ACC_FO_{i}",
        "amount": 400,
        "timestamp": base_time + timedelta(hours=40 + i)
    })

# ---------------- SHELL FRAUD (STRUCTURED & VALID) ----------------
shell_chain = ["ACC_S1", "ACC_S2", "ACC_S3", "ACC_S4"]

amount = 1500
time_start = base_time + timedelta(hours=60)

for i in range(len(shell_chain) - 1):
    rows.append({
        "transaction_id": str(uuid.uuid4()),
        "sender_id": shell_chain[i],
        "receiver_id": shell_chain[i+1],
        "amount": amount + random.uniform(-50, 50),  # small variation
        "timestamp": time_start + timedelta(hours=i)
    })

# ---------------- SAVE FILE ----------------
df = pd.DataFrame(rows)
df.to_csv("test_1500_dataset.csv", index=False)

print("Generated dataset with", len(df), "transactions")
