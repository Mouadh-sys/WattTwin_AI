import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from agent_service.governance.auth import generate_key
t, h = generate_key()
print("token (give to the user, shown once):", t, "\nkey_sha256 (put in API_KEYS_JSON):", h)
